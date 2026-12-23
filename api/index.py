"""Vercel Python Serverless entrypoint for FormReady interactive web demo.

Uses writable /tmp storage on Vercel while keeping the exact same FormReady engine
and UI as local `python demo/web_app.py`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("FORMREADY_STATE_DIR", "/tmp/formready_runtime")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from demo.web_app import FormReadyHandler, ensure_initialized  # noqa: E402

ensure_initialized()


class handler(FormReadyHandler):
    """Vercel serverless HTTP handler."""
