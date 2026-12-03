"""Initialize the dashboard database and write a single-use lead setup shortcut."""

import argparse
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from core.dashboard import digest, transaction


def initialize(origin, shortcut):
    parsed = urlsplit(origin)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Supply the HTTPS origin of the dashboard.")
    schema = (
        Path(__file__).resolve().parents[1] / "core" / "dashboard.sql"
    ).read_text()
    token = secrets.token_urlsafe(32)
    with transaction() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(728941)")
        for statement in schema.split(";"):
            if statement.strip():
                cur.execute(statement)
        cur.execute("SELECT 1 FROM members WHERE role='lead'")
        if cur.fetchone():
            return
        cur.execute("DELETE FROM lead_setup")
        cur.execute(
            "INSERT INTO lead_setup VALUES (%s, now()+interval '7 days')",
            (digest(token),),
        )
        shortcut.parent.mkdir(parents=True, exist_ok=True)
        shortcut.write_text(
            "[InternetShortcut]\nURL=" + origin.rstrip("/") + "/#setup=" + token + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    parser.add_argument("shortcut", type=Path)
    args = parser.parse_args()
    initialize(args.origin, args.shortcut)
