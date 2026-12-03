"""Authenticated, shared team conversations stored in Postgres."""

import hashlib
import hmac
import os
import re
import secrets
import ssl
from contextlib import contextmanager
from http.cookies import SimpleCookie
from urllib.parse import unquote, urlsplit
from uuid import UUID

import pg8000.dbapi
from final_expense_chatbot import INSTRUCTIONS, ask_groq

COOKIE = "__Host-bali_session"


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@contextmanager
def transaction():
    url = urlsplit(os.environ["DATABASE_URL"])
    db = pg8000.dbapi.connect(
        user=unquote(url.username),
        password=unquote(url.password),
        host=url.hostname,
        port=url.port or 5432,
        database=url.path[1:],
        ssl_context=ssl.create_default_context(),
        timeout=12,
    )
    try:
        yield db.cursor()
        db.commit()
    finally:
        db.close()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    key = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=32768,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
    )
    return salt + "." + key.hex()


def credentials(data, new=False):
    name, password = data.get("username"), data.get("password")
    if not isinstance(name, str) or not re.fullmatch(
        r"[a-z0-9_.-]{3,40}", name.strip().lower()
    ):
        raise Problem(
            400,
            "Use a username of 3 to 40 letters, numbers, dots, dashes or underscores.",
        )
    if (
        not isinstance(password, str)
        or len(password) > 256
        or (new and len(password) < 12)
    ):
        raise Problem(
            400,
            (
                "Use a password of 12 to 256 characters."
                if new
                else "Enter your password."
            ),
        )
    return name.strip().lower(), password


def create_member(cur, name, password, role):
    cur.execute(
        "INSERT INTO members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING username",
        (name, role, password_hash(password, secrets.token_hex(16))),
    )
    if not cur.fetchone():
        raise Problem(409, "That username is already in use.")


def session_hash(headers):
    cookie = SimpleCookie()
    cookie.load(headers.get("Cookie", ""))
    token = cookie.get(COOKIE)
    return digest(token.value if token else "")


def identity(cur, headers):
    cur.execute(
        "SELECT username,role FROM sessions JOIN members USING(username) "
        "WHERE token_hash=%s AND expires>now()",
        (session_hash(headers),),
    )
    user = cur.fetchone()
    if not user:
        raise Problem(401, "Sign in to open your dashboard.")
    return user


def limit_login(name, ip):
    # Commit attempts independently so a failed password cannot roll back its counter.
    with transaction() as cur:
        cur.execute("DELETE FROM login_limits WHERE expires <= now()")
        for bucket, maximum in (("ip/" + ip, 80), ("name/" + name, 12)):
            cur.execute(
                "INSERT INTO login_limits VALUES (%s,1,now()+interval '10 minutes') "
                "ON CONFLICT (bucket) DO UPDATE SET attempts=login_limits.attempts+1 RETURNING attempts",
                (digest(bucket),),
            )
            if cur.fetchone()[0] > maximum:
                raise Problem(
                    429, "Too many sign-in attempts. Try again in ten minutes."
                )


def uuid_value(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise Problem(400, "Invalid chat or message ID.")


def thread(cur, user, chat_id):
    cur.execute(
        "SELECT owner,title,revision FROM chats WHERE id=%s AND (owner=%s OR %s='lead')",
        (chat_id, user[0], user[1]),
    )
    row = cur.fetchone()
    if not row:
        raise Problem(404, "Chat not found.")
    return row


def read_chat(cur, user, chat_id):
    owner, title, revision = thread(cur, user, chat_id)
    cur.execute(
        "SELECT author,role,question,answer FROM turns JOIN members ON username=author "
        "WHERE chat_id=%s AND seq<=%s ORDER BY seq",
        (chat_id, revision),
    )
    return dict(
        id=chat_id,
        owner=owner,
        title=title,
        revision=revision,
        turns=[
            dict(author=a, role=r, text=q, answer=b) for a, r, q, b in cur.fetchall()
        ],
    )


def listed(cur, user, page):
    if type(page) is not int or not 0 <= page < 100000:
        raise Problem(400, "Invalid page.")
    cur.execute(
        "SELECT id,owner,title,revision FROM chats WHERE owner=%s OR %s='lead' "
        "ORDER BY updated DESC,id LIMIT 31 OFFSET %s",
        (user[0], user[1], page * 30),
    )
    rows = cur.fetchall()
    return dict(
        chats=[
            dict(id=str(i), owner=o, title=t, revision=v) for i, o, t, v in rows[:30]
        ],
        more=len(rows) > 30,
    )


def send_message(headers, data):
    chat_id, request_id = uuid_value(data.get("id")), uuid_value(data.get("requestId"))
    text, revision = data.get("text"), data.get("revision")
    if (
        not isinstance(text, str)
        or not 0 < len(text.strip()) <= 3000
        or type(revision) is not int
        or revision < 0
    ):
        raise Problem(400, "Enter a message of up to 3,000 characters.")
    text = text.strip()
    note = data.get("mode") == "reply"
    with transaction() as cur:
        user = identity(cur, headers)
        if note and user[1] != "lead":
            raise Problem(403, "Only a team lead can send a team reply.")
        cur.execute("SELECT 1 FROM chats WHERE id=%s", (chat_id,))
        if cur.fetchone() or revision:
            _, _, current = thread(cur, user, chat_id)
        else:
            current = 0
        cur.execute(
            "SELECT author FROM turns WHERE chat_id=%s AND request_id=%s",
            (chat_id, request_id),
        )
        prior = cur.fetchone()
        if prior and prior[0] == user[0]:
            return read_chat(cur, user, chat_id)
        if revision != current:
            raise Problem(
                409, "A new reply arrived. Review the chat before sending again."
            )
        cur.execute(
            "SELECT question,answer FROM turns WHERE chat_id=%s AND answer IS NOT NULL "
            "ORDER BY seq DESC LIMIT 7",
            (chat_id,),
        )
        history = list(reversed(cur.fetchall()))
    answer = None
    if not note:
        messages = [dict(role="system", content=INSTRUCTIONS)]
        for question, previous in history:
            messages.extend(
                [
                    dict(role="user", content=question),
                    dict(role="assistant", content=previous),
                ]
            )
        messages.append(dict(role="user", content=text))
        answer = ask_groq(os.environ["GROQ_API_KEY"], messages)
    with transaction() as cur:
        user = identity(cur, headers)
        if revision == 0:
            cur.execute(
                "INSERT INTO chats (id,owner,title) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (chat_id, user[0], text[:84]),
            )
        thread(cur, user, chat_id)
        cur.execute(
            "UPDATE chats SET revision=revision+1,updated=now() "
            "WHERE id=%s AND revision=%s AND (owner=%s OR %s='lead') RETURNING revision",
            (chat_id, revision, user[0], user[1]),
        )
        if cur.fetchone():
            cur.execute(
                "INSERT INTO turns VALUES (%s,%s,%s,%s,%s,%s)",
                (chat_id, revision + 1, request_id, user[0], text, answer),
            )
        else:
            cur.execute(
                "SELECT 1 FROM turns WHERE chat_id=%s AND request_id=%s AND author=%s",
                (chat_id, request_id, user[0]),
            )
            if not cur.fetchone():
                raise Problem(
                    409, "A new reply arrived. Review the chat before sending again."
                )
        return read_chat(cur, user, chat_id)


def dispatch(headers, data, ip):
    action = data.get("action")
    if action == "send":
        return send_message(headers, data), None
    if action in ("setup", "login"):
        name, password = credentials(data, new=action == "setup")
        limit_login(name, ip)
    with transaction() as cur:
        if action in ("setup", "login"):
            if action == "setup":
                token = data.get("token")
                cur.execute(
                    "DELETE FROM lead_setup WHERE token_hash=%s AND expires>now() "
                    "AND NOT EXISTS (SELECT 1 FROM members WHERE role='lead') RETURNING token_hash",
                    (digest(token if isinstance(token, str) else ""),),
                )
                if not cur.fetchone():
                    raise Problem(
                        403, "This setup link is invalid, expired or already used."
                    )
                create_member(cur, name, password, "lead")
            else:
                cur.execute(
                    "SELECT password_hash FROM members WHERE username=%s", (name,)
                )
                row = cur.fetchone()
                stored = row[0] if row else "0" * 32 + "." + "0" * 128
                if not hmac.compare_digest(
                    stored, password_hash(password, stored.split(".")[0])
                ):
                    raise Problem(401, "Username or password is incorrect.")
            token = secrets.token_urlsafe(32)
            cur.execute("DELETE FROM sessions WHERE expires<=now()")
            cur.execute(
                "INSERT INTO sessions VALUES (%s,%s,now()+interval '12 hours')",
                (digest(token), name),
            )
            return {}, token
        if action == "logout":
            cur.execute(
                "DELETE FROM sessions WHERE token_hash=%s", (session_hash(headers),)
            )
            return {}, ""
        user = identity(cur, headers)
        if action == "createTrainee":
            if user[1] != "lead":
                raise Problem(403, "Only the team lead can create trainee accounts.")
            create_member(cur, *credentials(data, new=True), "trainee")
            return {}, None
        if action == "list":
            return (
                dict(
                    username=user[0],
                    role=user[1],
                    **listed(cur, user, data.get("page", 0))
                ),
                None,
            )
        if action == "read":
            return read_chat(cur, user, uuid_value(data.get("id"))), None
        raise Problem(400, "Unknown dashboard action.")
