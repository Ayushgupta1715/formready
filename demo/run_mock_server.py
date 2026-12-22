"""Minimal local HTTP server to simulate a live official notice URL changing to Corrigendum #2.

Usage:
    python demo/run_mock_server.py --version v1   # serves SSC Notice v1 on http://127.0.0.1:8787/notice.txt
    python demo/run_mock_server.py --version v2   # switches live URL to Corrigendum #2
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

NOTICES_DIR = Path(__file__).resolve().parent / "notices"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=["v1", "v2"], default="v1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    filename = "ssc_notice_v1.txt" if args.version == "v1" else "ssc_notice_v2_corrigendum.txt"
    payload = (NOTICES_DIR / filename).read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt: str, *msg_args: object) -> None:
            print(f"[mock-notice:{args.version}] {fmt % msg_args}")

    server = HTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Serving {filename} at http://127.0.0.1:{args.port}/notice.txt (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
