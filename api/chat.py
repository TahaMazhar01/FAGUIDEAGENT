"""Team-only web entry point for the desktop assistant."""
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler

from final_expense_chatbot import INSTRUCTIONS, ask_groq


class handler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        secret = os.getenv("TEAM_ACCESS_CODE")
        key = os.getenv("GROQ_API_KEY")
        if not secret or not key:
            return self.respond(503, {"error": "Team chat is not configured yet."})
        code = self.headers.get("Authorization", "")
        if not hmac.compare_digest(code.encode(), ("Bearer " + secret).encode()):
            return self.respond(401, {"error": "Check your team access code."})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 100000:
                return self.respond(413, {"error": "Please start a new chat or shorten your message."})
            turns = json.loads(self.rfile.read(length))["messages"]
            if not isinstance(turns, list) or not 1 <= len(turns) <= 15 or len(turns) % 2 != 1:
                raise ValueError
            messages = [{"role": "system", "content": INSTRUCTIONS}]
            for index, turn in enumerate(turns):
                role = "assistant" if index % 2 else "user"
                content = turn["content"]
                limit = 12000 if role == "assistant" else 3000
                if turn["role"] != role or not isinstance(content, str) or not 0 < len(content.strip()) <= limit:
                    raise ValueError
                messages.append({"role": role, "content": content})
        except (ValueError, KeyError, TypeError):
            return self.respond(400, {"error": "Please check your message and try again."})
        try:
            answer = ask_groq(key, messages)
        except Exception:
            return self.respond(502, {"error": "The assistant could not reply. Please try again."})
        self.respond(200, {"answer": answer})
