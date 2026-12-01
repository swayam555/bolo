"""A stand-in for Google's Gemini generateContent API, for tests."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeGemini:
    def __init__(self):
        self.requests = []           # (path, body, key header)
        self.text = "Tum kya kar rahe ho?"
        self.status = 200
        self.gone = set()            # model ids that answer 404 "no longer available"
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                outer.requests.append((self.path, body, self.headers.get("x-goog-api-key")))
                model = self.path.split("/models/")[-1].split(":")[0]
                status = 404 if model in outer.gone else outer.status
                if status != 200:
                    self.send_response(status)
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"scripted"}}')
                    return
                data = json.dumps({"candidates": [{"content": {"parts": [{"text": outer.text}]}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1beta"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def models(self):
        return [p.split("/models/")[-1].split(":")[0] for p, _, _ in self.requests]

    def close(self):
        self.server.shutdown()
