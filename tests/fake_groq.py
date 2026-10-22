"""A stand-in for Groq's API (speech + chat), for tests. Answers are scripted, every
request is recorded. Run as a script for the e2e tests: `python fake_groq.py PORTFILE`."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeGroq:
    def __init__(self):
        self.requests = []          # (path, fields) for every call
        self.asr_text = "तुम क्या कर रहे हो"
        self.llm_text = "Tum kya kar rahe ho?"
        self.status = 200           # set 429 / 401 / 500 to simulate failures
        self.delay = 0.0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                import time
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                fields = {}
                if self.path.endswith("/audio/transcriptions"):
                    for part in body.split(b"--"):
                        if b'name="' in part and b"filename=" not in part:
                            name = part.split(b'name="', 1)[1].split(b'"', 1)[0].decode()
                            fields[name] = part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0].decode()
                    fields["audio_bytes"] = len(body)
                else:
                    fields = json.loads(body or b"{}")
                fields["auth"] = self.headers.get("Authorization")
                outer.requests.append((self.path, fields))
                time.sleep(outer.delay)
                if outer.status != 200:
                    self.send_response(outer.status)
                    self.send_header("retry-after", "30")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"scripted failure"}}')
                    return
                if self.path.endswith("/audio/transcriptions"):
                    reply = {"text": outer.asr_text, "language": fields.get("language", "hi"),
                             "segments": [{"text": outer.asr_text, "no_speech_prob": 0.01, "avg_logprob": -0.2}]}
                else:
                    reply = {"choices": [{"message": {"content": outer.llm_text}}]}
                data = json.dumps(reply, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/openai/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def paths(self):
        return [p.rsplit("/", 1)[-1] for p, _ in self.requests]

    def close(self):
        self.server.shutdown()


if __name__ == "__main__":
    f = FakeGroq()
    with open(sys.argv[1], "w") as out:
        out.write(f.url)
    threading.Event().wait()
