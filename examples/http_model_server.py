"""A minimal HTTP endpoint for your model, in the format `--models http:<url>` expects.

    python examples/http_model_server.py              # serves examples/my_model.py on http://127.0.0.1:9000/predict
    acuity try --model http:http://127.0.0.1:9000/predict

Request (POST, JSON):  {"image": "<base64 PNG>", "question": "...", "prompt": "<question + answer format>"}
Response (JSON):       {"answer": <number or option text>}       (plain text is accepted too)
"""
from __future__ import annotations

import base64
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from my_model import predict


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        img = Image.open(io.BytesIO(base64.b64decode(body["image"]))).convert("RGB") if body.get("image") else None
        out = json.dumps({"answer": predict(img, body.get("question", ""))}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print(f"serving examples/my_model.py on http://127.0.0.1:{port}/predict")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
