"""With the AI stopped, an uploaded invoice must still be logged as needs_review and alert accounts.

    python3 test/run_fallback.py      # stop the AI service first
"""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_demo import SAMPLES, upload  # noqa: E402

alerts = []


class AlertCatcher(BaseHTTPRequestHandler):
    def do_POST(self):
        alerts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


server = HTTPServer(("127.0.0.1", 8788), AlertCatcher)
threading.Thread(target=server.serve_forever, daemon=True).start()
t = time.time()
got = upload(SAMPLES / "01_uk_vat.pdf")
secs = round(time.time() - t)
time.sleep(4)
server.shutdown()
print(json.dumps({k: got.get(k) for k in ("file", "status", "issues")}))
ok = got.get("status") == "needs_review" and len(alerts) == 1 and "extraction failed" in alerts[0]["text"]
print(f"ai-down: {'PASS' if ok else 'FAIL'} in {secs} s, alerts received: {len(alerts)}")
sys.exit(0 if ok else 1)
