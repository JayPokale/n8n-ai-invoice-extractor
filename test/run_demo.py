"""Upload the 8 sample invoices to the running workflow and score the results field by field.

    python3 test/run_demo.py [webhook_url]

Samples and ground truth are those of the Python version (copied into test/samples), scored by test/score.py.
A listener on 127.0.0.1:8788 stands in for the Slack webhook. Writes out/invoices.json and out/alerts.json.
"""
import json
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "test" / "samples"
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5678/webhook/invoice-in"
alerts = []


class AlertCatcher(BaseHTTPRequestHandler):
    def do_POST(self):
        alerts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def upload(pdf):
    """multipart/form-data with the file in the field 'data', like a form upload."""
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"data\"; filename=\"{pdf.name}\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n").encode() + pdf.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(URL, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def main():
    server = HTTPServer(("127.0.0.1", 8788), AlertCatcher)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = []
    for pdf in sorted(SAMPLES.glob("*.pdf")):
        t = time.time()
        got = upload(pdf)
        results.append(got)
        print(f"{pdf.name:<28} {got.get('status'):<13} {round(time.time() - t, 1):>5} s  {'; '.join(got.get('issues') or [])}")
    time.sleep(4)
    server.shutdown()
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / "invoices.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    (out / "alerts.json").write_text(json.dumps(alerts, indent=2, ensure_ascii=False) + "\n")
    print(f"\nreview alerts received: {len(alerts)} (needs_review: {sum(r.get('status') == 'needs_review' for r in results)})\n")
    score = subprocess.run([sys.executable, str(ROOT / "test" / "score.py"), str(out / "invoices.json"),
                            str(SAMPLES / "expected.json")], capture_output=True, text=True)
    print(score.stdout, score.stderr)
    sys.exit(score.returncode)


if __name__ == "__main__":
    main()
