import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit
from core.dashboard import COOKIE, Problem, dispatch


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        cookie = None
        try:
            origin = self.headers.get("Origin")
            if (
                origin
                and urlsplit(origin).netloc.lower()
                != self.headers.get("Host", "").lower()
            ):
                raise Problem(403, "Open the dashboard to continue.")
            if self.headers.get_content_type() != "application/json":
                raise Problem(415, "Send a JSON request.")
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 18000:
                raise Problem(413, "Request is too large or empty.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise Problem(400, "Invalid request.")
            ip = self.headers.get("x-vercel-forwarded-for") or self.client_address[0]
            payload, cookie = dispatch(self.headers, data, ip.split(",")[0].strip())
            status = 200
        except Problem as error:
            status, payload = error.status, {"error": str(error)}
        except (json.JSONDecodeError, UnicodeDecodeError):
            status, payload = 400, {"error": "Invalid request."}
        except Exception:
            status, payload = 503, {
                "error": "The dashboard could not finish that request. Please try again."
            }
        encoded = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        if cookie is not None:
            self.send_header(
                "Set-Cookie",
                f"{COOKIE}={cookie}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={43200 if cookie else 0}",
            )
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)
