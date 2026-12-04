import os
import secrets
import unittest
from unittest.mock import patch
from uuid import uuid4

from core.dashboard import COOKIE, Problem, create_member, dispatch, transaction


@unittest.skipUnless(
    os.getenv("DASHBOARD_DB_TEST") == "1",
    "Requires a provisioned dashboard test database",
)
class DashboardAccessTests(unittest.TestCase):
    def setUp(self):
        suffix = uuid4().hex[:14]
        self.lead, self.trainee, self.other = [
            prefix + suffix for prefix in ("lead", "trainee", "other")
        ]
        self.password = secrets.token_urlsafe(24)
        with transaction() as cur:
            create_member(cur, self.lead, self.password, "lead")
        self.addCleanup(self.remove_fixtures)

    def remove_fixtures(self):
        with transaction() as cur:
            names = (self.lead, self.trainee, self.other)
            cur.execute("DELETE FROM chats WHERE owner IN (%s,%s,%s)", names)
            cur.execute("DELETE FROM members WHERE username IN (%s,%s,%s)", names)

    def call(self, action, headers=None, **data):
        return dispatch(headers or {}, dict(action=action, **data), self.lead)

    def login(self, username):
        _, token = self.call("login", username=username, password=self.password)
        return {"Cookie": COOKIE + "=" + token}

    def test_persistent_chat_and_role_boundaries(self):
        lead = self.login(self.lead)
        for name in (self.trainee, self.other):
            self.call("createTrainee", lead, username=name, password=self.password)
        trainee, other = self.login(self.trainee), self.login(self.other)
        message = dict(
            id=str(uuid4()),
            revision=0,
            requestId=str(uuid4()),
            text="Start practice in English",
        )
        with patch.dict(os.environ, GROQ_API_KEY="test"):
            chat, _ = self.call("send", trainee, **message)
            same, _ = self.call("send", trainee, **message)
        self.assertEqual(chat, same)
        self.assertIn("already have life insurance", chat["turns"][0]["answer"])
        self.assertFalse(self.call("list", other)[0]["chats"])
        for action, data in (("read", dict(id=message["id"])), ("send", message)):
            with self.assertRaises(Problem) as error:
                self.call(action, other, **data)
            self.assertEqual(error.exception.status, 404)
        with self.assertRaises(Problem) as error:
            self.call(
                "createTrainee",
                trainee,
                username="invalid-account",
                password=self.password,
            )
        self.assertEqual(error.exception.status, 403)
        reply = dict(
            message,
            mode="reply",
            requestId=str(uuid4()),
            text="Ask about their existing policy.",
            revision=1,
        )
        with self.assertRaises(Problem) as error:
            self.call("send", trainee, **reply)
        self.assertEqual(error.exception.status, 403)
        self.call("send", lead, **reply)
        delta, _ = self.call("send", lead, **dict(reply, incremental=True))
        self.assertEqual(delta["afterRevision"], 1)
        self.assertEqual([turn["text"] for turn in delta["turns"]], [reply["text"]])
        with patch.dict(os.environ, GROQ_API_KEY="test"):
            greeting, _ = self.call(
                "send",
                trainee,
                **dict(
                    message,
                    requestId=str(uuid4()),
                    text="end practice",
                    revision=2,
                    incremental=True,
                )
            )
        self.assertEqual(greeting["revision"], 3)
        self.assertEqual(len(greeting["turns"]), 1)
        final, _ = self.call("read", trainee, id=message["id"])
        self.assertEqual(final["turns"][1]["author"], self.lead)
        self.assertIsNone(final["turns"][1]["answer"])
        with self.assertRaises(Problem) as error:
            self.call("send", lead, **dict(reply, requestId=str(uuid4())))
        self.assertEqual(error.exception.status, 409)
        self.call("logout", lead)
        with self.assertRaises(Problem) as error:
            self.call("list", lead)
        self.assertEqual(error.exception.status, 401)
