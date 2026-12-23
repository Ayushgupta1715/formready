"""FormReady — Impeccable Local Interactive Workbench (100% local, zero external uploads).

Inspired by realistic messaging-first OpenClaw demos: shows the actual agent
conversation, the live document workbench with a draggable Before/After wipe
slider, real SHA-256 notice diffs, and every local tool call as it executes.

Run:
    python demo/web_app.py
Open:
    http://127.0.0.1:8080
"""

from __future__ import annotations

import base64
import difflib
import json
import mimetypes
import os
import shutil
import sys
import time
from datetime import datetime
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from demo.generate_demo_assets import generate_all  # noqa: E402
from formready.fixer import fix_image_document  # noqa: E402
from formready.image_checks import audit_form  # noqa: E402
from formready.models import NoticeSpec  # noqa: E402
from formready.notice_parser import PRESETS, parse_notice  # noqa: E402
from formready.vault import Vault  # noqa: E402
from formready.watcher import check_form_for_updates  # noqa: E402

NOTICES_DIR = ROOT / "demo" / "notices"
STATE_DIR = Path(os.environ.get("FORMREADY_STATE_DIR") or (ROOT / "demo" / "web_runtime"))
ASSETS_DIR = STATE_DIR / "assets"
LIVE_NOTICE = STATE_DIR / "live_notice.txt"
WEB_VAULT = Vault(STATE_DIR / "vault")

# Runtime session memory for realistic chat/trace/diff replay
SESSION: dict[str, Any] = {
    "demo_assets": {},
    "original_photo_path": None,
    "original_signature_path": None,
    "prev_notice_text": None,
    "prev_notice_sha": None,
    "current_notice_text": "",
    "chat": [],
    "trace": [],
    "last_event": None,
    "mode_label": "ssc",
}


def _now_hhmm() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _img_data_url(path_str: str | None) -> str | None:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists() or p.suffix.lower() == ".pdf":
        return None
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _file_info(path_str: str | None) -> dict[str, Any] | None:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists():
        return None
    info: dict[str, Any] = {"name": p.name, "kb": round(p.stat().st_size / 1024, 1)}
    if p.suffix.lower() != ".pdf":
        try:
            from PIL import Image

            with Image.open(p) as im:
                info["format"] = (im.format or p.suffix.lstrip(".")).upper()
                info["width_px"] = im.size[0]
                info["height_px"] = im.size[1]
                dpi = im.info.get("dpi")
                if isinstance(dpi, tuple) and len(dpi) == 2 and dpi[0]:
                    info["dpi"] = f"{round(float(dpi[0]))} DPI"
                else:
                    info["dpi"] = "Missing"
        except Exception:
            pass
    return info


def _add_chat(role: str, title: str, body: str, tone: str = "neutral", meta: str = "") -> None:
    SESSION["chat"].append(
        {
            "role": role,  # "user" | "agent" | "system"
            "time": _now_hhmm(),
            "title": title,
            "body": body,
            "tone": tone,  # "neutral" | "ok" | "warn" | "alert" | "quiet"
            "meta": meta,
        }
    )


def _add_trace(tool: str, args: str, duration_ms: int, outcome: str, ok: bool = True) -> None:
    SESSION["trace"].insert(
        0,
        {
            "time": _now_hhmm(),
            "tool": tool,
            "args": args,
            "duration_ms": duration_ms,
            "outcome": outcome,
            "ok": ok,
        },
    )
    SESSION["trace"] = SESSION["trace"][:18]


def _notice_diff_lines() -> list[dict[str, str]]:
    if not SESSION["prev_notice_text"]:
        return [
            {"kind": "ctx", "text": line}
            for line in SESSION["current_notice_text"].splitlines()
        ]
    diff = list(
        difflib.unified_diff(
            SESSION["prev_notice_text"].splitlines(),
            SESSION["current_notice_text"].splitlines(),
            fromfile="notice_v1.txt",
            tofile="corrigendum_2.txt",
            lineterm="",
            n=2,
        )
    )
    rows: list[dict[str, str]] = []
    for line in diff:
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("@@"):
            rows.append({"kind": "hunk", "text": line})
        elif line.startswith("+"):
            rows.append({"kind": "add", "text": line[1:]})
        elif line.startswith("-"):
            rows.append({"kind": "del", "text": line[1:]})
        else:
            rows.append({"kind": "ctx", "text": line[1:] if line.startswith(" ") else line})
    return rows


def reset_demo_state(photo_key: str = "photo_bad", mode: str = "ssc") -> dict[str, Any]:
    if STATE_DIR.exists():
        shutil.rmtree(STATE_DIR)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    assets = generate_all(output_dir=ASSETS_DIR)

    if mode == "us-passport":
        notice_src = NOTICES_DIR / "us_passport_notice.txt"
        user_msg = "Check this photo against the US Passport 2×2 in rules."
    else:
        notice_src = NOTICES_DIR / "ssc_notice_v1.txt"
        user_msg = "Enroll my SSC 2026 notice and check my photo, signature, and ID PDF."

    shutil.copy2(notice_src, LIVE_NOTICE)
    notice_text = LIVE_NOTICE.read_text(encoding="utf-8")

    t0 = time.perf_counter()
    notice = parse_notice(str(LIVE_NOTICE))
    t_parse = max(1, int((time.perf_counter() - t0) * 1000))

    docs: dict[str, str] = {"photo": str(assets[photo_key])}
    if "signature" in notice.docs:
        docs["signature"] = str(assets["signature_bad"])
    if "id_doc" in notice.docs:
        docs["id_doc"] = str(assets["id_pdf"])

    t1 = time.perf_counter()
    report = audit_form("live-demo", notice, docs)
    t_audit = max(1, int((time.perf_counter() - t1) * 1000))

    WEB_VAULT.upsert_form(
        form_id="live-demo",
        notice_source=str(LIVE_NOTICE),
        notice_spec=notice,
        docs=docs,
        is_preset=False,
        last_report=report,
    )

    SESSION["demo_assets"] = {k: str(v) for k, v in assets.items()}
    SESSION["original_photo_path"] = str(assets[photo_key])
    SESSION["original_signature_path"] = str(assets["signature_bad"]) if "signature" in docs else None
    SESSION["prev_notice_text"] = None
    SESSION["prev_notice_sha"] = None
    SESSION["current_notice_text"] = notice_text
    SESSION["chat"] = []
    SESSION["trace"] = []
    SESSION["last_event"] = None
    SESSION["mode_label"] = mode

    _add_trace("parse_notice", f"{notice_src.name}", t_parse, f"confidence={notice.confidence}, sha={notice.source_sha256[:10]}")
    _add_trace("audit_form", "live-demo", t_audit, f"overall={report.overall_status}", ok=(report.overall_status == "READY"))

    _add_chat("user", "You", user_msg, meta=f"Attached: {Path(docs['photo']).name}")
    failed = sum(len(d.failed_checks) for d in report.documents.values())
    if report.overall_status == "READY":
        _add_chat("agent", "FormReady", "Every document matches the official notice. Vault locked and monitoring started.", tone="ok")
    else:
        has_retake = any(d.status == "RETAKE_REQUIRED" for d in report.documents.values())
        if has_retake:
            _add_chat(
                "agent",
                "FormReady",
                f"Checked against {notice.title}. Found {failed} issues — including quality defects I will NOT fake. Please retake the photo (see audit sheet).",
                tone="alert",
                meta="Honest guardrail triggered: RETAKE_REQUIRED",
            )
        else:
            _add_chat(
                "agent",
                "FormReady",
                f"Checked against {notice.title}. Found {failed} technical mismatches (format, size, aspect ratio, DPI). Original files untouched — tap Auto-Fix Locally to stage compliant copies.",
                tone="warn",
                meta=f"SHA-256 snapshot: {notice.source_sha256[:12]}",
            )
    return snapshot()


def ensure_initialized() -> None:
    """Safely seed state on serverless cold starts (e.g., Vercel /tmp reset)."""
    if "live-demo" not in WEB_VAULT.list_forms() or not LIVE_NOTICE.exists():
        reset_demo_state("photo_bad", "ssc")


def snapshot() -> dict[str, Any]:
    ensure_initialized()
    rec = WEB_VAULT.get_form("live-demo")
    docs = rec.get("docs", {})
    staged = rec.get("staged_docs", {})
    notice_spec = rec.get("notice_spec", {})
    report = rec.get("last_report", {})

    # Always keep the original photo on the "Before" side so Before/After stays meaningful after approval
    before_photo = SESSION["original_photo_path"] or docs.get("photo")
    after_photo = staged.get("photo")
    if not after_photo and docs.get("photo") and docs.get("photo") != before_photo:
        after_photo = docs.get("photo")

    return {
        "form_id": "live-demo",
        "mode_label": SESSION["mode_label"],
        "notice": notice_spec,
        "status": rec.get("last_status", "UNKNOWN"),
        "report": report,
        "has_staged": bool(staged),
        "staged_count": len(staged),
        "images": {
            "before_photo": _img_data_url(before_photo),
            "before_meta": _file_info(before_photo),
            "after_photo": _img_data_url(after_photo),
            "after_meta": _file_info(after_photo),
            "after_is_approved": bool(after_photo and not staged.get("photo")),
            "before_sig": _img_data_url(SESSION["original_signature_path"]),
            "after_sig": _img_data_url(staged.get("signature") or (docs.get("signature") if docs.get("signature") != SESSION["original_signature_path"] else None)),
        },
        "notice_diff": _notice_diff_lines(),
        "prev_notice_sha": SESSION["prev_notice_sha"],
        "current_notice_sha": notice_spec.get("source_sha256", ""),
        "chat": SESSION["chat"],
        "trace": SESSION["trace"],
        "last_event": SESSION["last_event"],
        "presets": list(sorted(PRESETS.keys())),
    }


def run_fix() -> dict[str, Any]:
    ensure_initialized()
    rec = WEB_VAULT.get_form("live-demo")
    notice = NoticeSpec.from_dict(rec["notice_spec"])
    t0 = time.perf_counter()
    lines = []
    staged_any = False
    for doc_type, dspec in notice.docs.items():
        path = rec.get("docs", {}).get(doc_type, "")
        if not path or doc_type == "id_doc":
            continue
        res = fix_image_document(doc_type, path, dspec, WEB_VAULT.staged_dir("live-demo"))
        if res.staged_path:
            staged_any = True
            rec.setdefault("staged_docs", {})[doc_type] = res.staged_path
            kb = Path(res.staged_path).stat().st_size / 1024
            lines.append(f"{doc_type}: {res.before_status} -> {res.after_status} ({kb:.1f} KB staged)")
        elif res.blocked_reasons:
            lines.append(f"{doc_type}: refused auto-fix ({res.blocked_reasons[0]})")
        else:
            lines.append(f"{doc_type}: already compliant")
    WEB_VAULT.update_form_record("live-demo", rec)
    dur = max(1, int((time.perf_counter() - t0) * 1000))

    _add_trace("fix_image_document", "vault/staged/live-demo", dur, " | ".join(lines) or "no edits", ok=staged_any)
    _add_chat("user", "You", "Fix everything that is safe to fix locally.")
    if staged_any:
        _add_chat(
            "agent",
            "FormReady",
            "Done locally — originals untouched.\n" + "\n".join(f"• {ln}" for ln in lines) + "\n\nDrag the Before/After divider to inspect, then tap Approve Staged to promote.",
            tone="ok" if all("READY" in ln or "already" in ln for ln in lines) else "warn",
            meta="Written to vault/staged/live-demo/",
        )
    else:
        _add_chat(
            "agent",
            "FormReady",
            "Nothing staged: " + " ".join(lines),
            tone="alert",
            meta="Originals preserved safely",
        )
    return snapshot()


def run_approve() -> dict[str, Any]:
    ensure_initialized()
    t0 = time.perf_counter()
    promoted = WEB_VAULT.approve_staged("live-demo")
    rec = WEB_VAULT.get_form("live-demo")
    notice = NoticeSpec.from_dict(rec["notice_spec"])
    report = audit_form("live-demo", notice, rec.get("docs", {}))
    rec["last_status"] = report.overall_status
    rec["last_report"] = report.to_dict()
    WEB_VAULT.update_form_record("live-demo", rec)
    dur = max(1, int((time.perf_counter() - t0) * 1000))

    if not promoted:
        _add_trace("approve_staged", "live-demo", dur, "no staged files pending", ok=True)
        _add_chat("agent", "FormReady", "No staged files are waiting for approval right now.", tone="quiet")
        return snapshot()

    _add_trace("approve_staged", f"{len(promoted)} files", dur, f"status={report.overall_status}")
    _add_chat("user", "You", "Looks good — approve and promote staged files.")
    _add_chat(
        "agent",
        "FormReady",
        f"Promoted {len(promoted)} file(s) to vault/approved/live-demo/. Originals stay untouched. Current form status: {report.overall_status}.",
        tone="ok" if report.overall_status == "READY" else "warn",
        meta="Heartbeat watcher active",
    )
    return snapshot()


def run_check(trigger_corrigendum: bool) -> dict[str, Any]:
    ensure_initialized()
    prev_text = LIVE_NOTICE.read_text(encoding="utf-8") if LIVE_NOTICE.exists() else ""
    prev_sha = WEB_VAULT.get_form("live-demo").get("notice_spec", {}).get("source_sha256", "")

    if trigger_corrigendum:
        shutil.copy2(NOTICES_DIR / "ssc_notice_v2_corrigendum.txt", LIVE_NOTICE)

    t0 = time.perf_counter()
    ev = check_form_for_updates(WEB_VAULT, "live-demo", auto_stage=True)
    dur = max(1, int((time.perf_counter() - t0) * 1000))
    SESSION["last_event"] = ev

    if not ev.get("changed"):
        _add_trace("heartbeat.watch_check", "all forms", dur, "SHA-256 unchanged -> NO_REPLY")
        _add_chat(
            "system",
            "HEARTBEAT.md",
            "NO_REPLY — official notice SHA-256 is unchanged. Staying silent to save tokens and avoid spam.",
            tone="quiet",
            meta=f"Checked {prev_sha[:12]}",
        )
        return snapshot()

    SESSION["prev_notice_text"] = prev_text
    SESSION["prev_notice_sha"] = prev_sha
    SESSION["current_notice_text"] = LIVE_NOTICE.read_text(encoding="utf-8")

    diffs = [c["summary"] for c in ev.get("changes", [])]
    _add_trace(
        "corrigendum_detected",
        f"{prev_sha[:8]} -> {ev['report']['notice_title'][:18] if ev.get('report') else 'new'}",
        dur,
        f"{ev['prev_status']} -> {ev['new_status']} ({len(diffs)} rule shifts)",
        ok=False,
    )
    msg = (
        f"Status dropped: {ev['prev_status']} → {ev['new_status']}\n"
        + "\n".join(f"• {d}" for d in diffs)
    )
    if ev.get("projected_status") == "READY":
        msg += "\n\nI already re-fixed the affected file(s) into staging. Inspect the diff & slider, then tap Approve Staged to return to READY."
    _add_chat(
        "agent",
        "FormReady · Corrigendum Alert",
        msg,
        tone="alert",
        meta=f"{ev.get('version_label') or 'Updated notice'} · {ev.get('deadline') or ''}",
    )
    return snapshot()


def handle_custom_photo(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    ensure_initialized()
    suffix = Path(filename or "upload.jpg").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        suffix = ".jpg"
    upload_path = STATE_DIR / f"uploaded_photo{suffix}"
    upload_path.write_bytes(raw_bytes)

    rec = WEB_VAULT.get_form("live-demo")
    rec["docs"]["photo"] = str(upload_path)
    rec.get("staged_docs", {}).pop("photo", None)
    notice = NoticeSpec.from_dict(rec["notice_spec"])
    t0 = time.perf_counter()
    report = audit_form("live-demo", notice, rec["docs"])
    dur = max(1, int((time.perf_counter() - t0) * 1000))
    rec["last_status"] = report.overall_status
    rec["last_report"] = report.to_dict()
    WEB_VAULT.update_form_record("live-demo", rec)

    SESSION["original_photo_path"] = str(upload_path)
    _add_trace("audit_form", filename, dur, f"photo={report.documents['photo'].status}", ok=(report.overall_status == "READY"))
    _add_chat("user", "You", f"Check my uploaded photo ({filename}).", meta=f"{len(raw_bytes)/1024:.1f} KB · local only")
    p_status = report.documents["photo"].status
    _add_chat(
        "agent",
        "FormReady",
        f"Audited locally (never left your machine). Photo status: {p_status}."
        + (" Tap Auto-Fix Locally to stage a compliant copy." if p_status == "FIXABLE" else ""),
        tone="ok" if p_status == "READY" else ("warn" if p_status == "FIXABLE" else "alert"),
    )
    return snapshot()


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>FormReady — Local OpenClaw Agent Workbench</title>
<style>
  :root {
    --desk: #F4F5F7;
    --sheet: #FFFFFF;
    --subtle: #F9FAFB;
    --line: #E2E5EB;
    --line-strong: #CBD1DC;
    --ink: #14181F;
    --ink-2: #4B5565;
    --ink-3: #697386;
    --ok: #166534;
    --ok-bg: #ECFDF3;
    --ok-line: #B7E4C7;
    --warn: #92400E;
    --warn-bg: #FFFBEB;
    --warn-line: #FCD34D;
    --bad: #991B1B;
    --bad-bg: #FEF2F2;
    --bad-line: #FECACA;
    --accent: #183E35;
    --accent-hover: #102B25;
    --mono: ui-monospace, "Cascadia Code", "SFMono-Regular", Menlo, Consolas, monospace;
    --sans: ui-sans-serif, "Segoe UI", system-ui, -apple-system, Roboto, sans-serif;
    --shadow-sheet: 0 1px 2px rgba(20,24,31,.04), 0 10px 26px -14px rgba(20,24,31,.12);
    --shadow-btn: 0 1px 2px rgba(20,24,31,.06);
  }
  * { box-sizing: border-box; }
  ::selection { background: #D1FAE5; color: #064E3B; }
  html, body { height: 100%; }
  body {
    margin: 0;
    font-family: var(--sans);
    background: var(--desk);
    color: var(--ink);
    -webkit-font-smoothing: antialiased;
    font-size: 14px;
    line-height: 1.45;
  }

  /* Custom quiet scrollbars */
  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #D1D5DB; border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: #9CA3AF; }

  button:focus-visible, input:focus-visible, label:focus-visible, a:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  /* Top application bar */
  .topbar {
    background: var(--sheet);
    border-bottom: 1px solid var(--line);
    padding: 0 20px;
    height: 58px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    position: sticky;
    top: 0;
    z-index: 20;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  .brand-mark {
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: var(--accent);
    color: #fff;
    display: grid;
    place-items: center;
    flex-shrink: 0;
  }
  .brand-title {
    font-size: 15px;
    font-weight: 700;
    letter-spacing: -0.015em;
    color: var(--ink);
    white-space: nowrap;
  }
  .brand-sep { color: var(--line-strong); }
  .brand-sub {
    color: var(--ink-3);
    font-size: 13px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .top-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }
  .privacy-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    font-weight: 500;
    color: var(--ink-2);
    padding: 5px 10px;
    border-radius: 6px;
    border: 1px solid var(--line);
    background: var(--subtle);
  }
  .status-stamp {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.04em;
    padding: 5px 11px;
    border-radius: 6px;
    border: 1px solid var(--line);
    font-variant-numeric: tabular-nums;
  }
  .status-stamp.READY { background: var(--ok-bg); color: var(--ok); border-color: var(--ok-line); }
  .status-stamp.NOT_READY { background: var(--bad-bg); color: var(--bad); border-color: var(--bad-line); }

  /* Guided walkthrough strip */
  .scenario-bar {
    background: var(--subtle);
    border-bottom: 1px solid var(--line);
    padding: 10px 20px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: 1px solid var(--line-strong);
    background: var(--sheet);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 12.5px;
    font-weight: 600;
    padding: 7px 12px;
    border-radius: 7px;
    cursor: pointer;
    box-shadow: var(--shadow-btn);
    transition: background .14s ease, border-color .14s ease, transform .12s ease;
    white-space: nowrap;
  }
  .btn:hover:not(:disabled) { background: #F1F3F6; border-color: #AEB7C6; }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn:disabled { opacity: .45; cursor: not-allowed; }
  .btn.primary { background: var(--accent); border-color: var(--accent); color: #FFFFFF; }
  .btn.primary:hover:not(:disabled) { background: var(--accent-hover); border-color: var(--accent-hover); }
  .btn.danger { background: var(--bad-bg); border-color: var(--bad-line); color: var(--bad); }
  .btn.danger:hover:not(:disabled) { background: #FEE2E2; }
  .btn.ok { background: var(--ok-bg); border-color: var(--ok-line); color: var(--ok); }
  .btn.ok:hover:not(:disabled) { background: #D1FAE5; }
  .btn.quiet { border-color: transparent; background: transparent; box-shadow: none; color: var(--ink-2); }
  .btn.quiet:hover:not(:disabled) { background: #E9ECEF; color: var(--ink); }
  .spacer { flex: 1; }
  .divider-v { width: 1px; height: 22px; background: var(--line); margin: 0 2px; }
  input[type="file"] { display: none; }

  /* Main 3-pane workbench */
  .shell {
    display: grid;
    grid-template-columns: 330px minmax(0, 1fr) 340px;
    height: calc(100vh - 110px);
    min-height: 620px;
  }
  @media (max-width: 1180px) {
    .shell { grid-template-columns: 300px minmax(0, 1fr); height: auto; }
    .pane-right { grid-column: 1 / -1; border-left: none; border-top: 1px solid var(--line); max-height: 460px; }
  }
  @media (max-width: 780px) {
    .shell { grid-template-columns: 1fr; height: auto; }
    .pane-chat, .pane-right { border: none; border-top: 1px solid var(--line); max-height: 440px; }
    .brand-sub, .brand-sep, .privacy-chip { display: none; }
    .topbar, .scenario-bar { padding-left: 14px; padding-right: 14px; }
    .pane-center { padding: 14px; }
  }

  .pane-chat {
    background: var(--sheet);
    border-right: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .pane-head {
    padding: 13px 16px;
    border-bottom: 1px solid var(--line);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-shrink: 0;
  }
  .pane-head h2 {
    margin: 0;
    font-size: 13px;
    font-weight: 700;
    color: var(--ink);
    display: flex;
    align-items: center;
    gap: 7px;
  }
  .pane-meta { font-size: 11.5px; color: var(--ink-3); font-family: var(--mono); }

  /* Conversation messages */
  .chat-feed {
    flex: 1;
    overflow-y: auto;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    background: #FAFBFD;
  }
  .msg {
    max-width: 94%;
    padding: 10px 12px;
    border-radius: 10px;
    border: 1px solid var(--line);
    background: var(--sheet);
    font-size: 13px;
    line-height: 1.48;
    animation: msgIn .22s cubic-bezier(.16,1,.3,1);
  }
  @keyframes msgIn {
    from { opacity: 0; transform: translateY(6px); }
    to { opacity: 1; transform: translateY(0); }
  }
  .msg.user {
    align-self: flex-end;
    background: var(--accent);
    border-color: var(--accent);
    color: #FFFFFF;
  }
  .msg.agent.ok { background: var(--ok-bg); border-color: var(--ok-line); color: #14532D; }
  .msg.agent.warn { background: var(--warn-bg); border-color: var(--warn-line); color: #78350F; }
  .msg.agent.alert { background: var(--bad-bg); border-color: var(--bad-line); color: #7F1D1D; }
  .msg.system.quiet {
    align-self: center;
    max-width: 100%;
    background: transparent;
    border: 1px dashed var(--line-strong);
    color: var(--ink-3);
    font-size: 11.5px;
    font-family: var(--mono);
    padding: 7px 10px;
  }
  .msg-head {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    font-size: 11px;
    font-weight: 700;
    margin-bottom: 4px;
    opacity: .8;
  }
  .msg-body { white-space: pre-wrap; }
  .msg-foot {
    margin-top: 6px;
    font-size: 11px;
    font-family: var(--mono);
    opacity: .72;
  }

  .chat-actions {
    border-top: 1px solid var(--line);
    padding: 10px 12px;
    background: var(--sheet);
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  /* Center dossier desk */
  .pane-center {
    overflow-y: auto;
    padding: 20px 24px 32px;
    background: var(--desk);
  }
  .dossier {
    max-width: 680px;
    margin: 0 auto;
    background: var(--sheet);
    border: 1px solid var(--line);
    border-radius: 12px;
    box-shadow: var(--shadow-sheet);
    overflow: hidden;
  }
  .dossier-head {
    padding: 18px 22px 16px;
    border-bottom: 1px solid var(--line);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }
  .dossier-head h1 {
    margin: 0;
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--ink);
  }
  .dossier-facts {
    margin-top: 5px;
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    font-size: 12.5px;
    color: var(--ink-3);
    font-variant-numeric: tabular-nums;
  }
  .dossier-facts span strong { color: var(--ink-2); font-weight: 600; }

  /* Before / After interactive wipe slider */
  .stage-section {
    padding: 18px 22px;
    border-bottom: 1px solid var(--line);
    background: var(--subtle);
  }
  .stage-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
  }
  .stage-bar h3 { margin: 0; font-size: 13px; font-weight: 700; color: var(--ink); }
  .stage-caption { font-size: 12px; color: var(--ink-3); font-family: var(--mono); }

  .wipe-wrap {
    display: grid;
    grid-template-columns: 230px minmax(0, 1fr);
    gap: 16px;
    align-items: start;
  }
  @media (max-width: 640px) { .wipe-wrap { grid-template-columns: 1fr; } }

  .wipe-frame {
    position: relative;
    width: 100%;
    aspect-ratio: 3.5 / 4.5;
    background: #FFFFFF;
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    overflow: hidden;
    user-select: none;
    touch-action: none;
    cursor: ew-resize;
  }
  .wipe-frame img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 35%;
    background: #FFFFFF;
    pointer-events: none;
  }
  .wipe-after {
    position: absolute;
    inset: 0;
    overflow: hidden;
    clip-path: inset(0 0 0 50%);
  }
  .wipe-handle {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 50%;
    width: 2px;
    background: var(--accent);
    transform: translateX(-1px);
    pointer-events: none;
  }
  .wipe-knob {
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: var(--sheet);
    border: 2px solid var(--accent);
    color: var(--accent);
    display: grid;
    place-items: center;
    box-shadow: 0 2px 8px rgba(0,0,0,.18);
  }
  .wipe-label {
    position: absolute;
    top: 8px;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.04em;
    padding: 3px 7px;
    border-radius: 4px;
    background: rgba(20,24,31,.78);
    color: #fff;
    pointer-events: none;
  }
  .wipe-label.left { left: 8px; }
  .wipe-label.right { right: 8px; background: rgba(22,101,52,.9); }

  .spec-table {
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }
  .spec-table th {
    text-align: left;
    font-size: 11px;
    font-weight: 700;
    color: var(--ink-3);
    padding: 6px 6px;
    border-bottom: 1px solid var(--line);
  }
  .spec-table th:first-child { width: 26%; }
  .spec-table th:nth-child(2), .spec-table th:nth-child(3) { width: 37%; }
  .spec-table td {
    padding: 7px 6px;
    border-bottom: 1px solid var(--line);
    color: var(--ink-2);
    overflow-wrap: anywhere;
    vertical-align: top;
  }
  .spec-table td.mono { font-family: var(--mono); color: var(--ink); font-size: 11.2px; }
  .spec-table td.filename { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .spec-table tr:last-child td { border-bottom: none; }

  .sig-row {
    margin-top: 14px;
    display: flex;
    gap: 12px;
    align-items: center;
    padding-top: 12px;
    border-top: 1px solid var(--line);
  }
  .sig-thumb {
    width: 132px;
    height: 60px;
    background: #FFFFFF;
    border: 1px solid var(--line);
    border-radius: 6px;
    display: grid;
    place-items: center;
    overflow: hidden;
  }
  .sig-thumb img { max-width: 100%; max-height: 100%; }

  /* Audit ledger */
  .audit-section { padding: 18px 22px 22px; }
  .audit-group { margin-bottom: 18px; }
  .audit-group:last-child { margin-bottom: 0; }
  .audit-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 8px;
    margin-bottom: 6px;
    border-bottom: 1px solid var(--line);
  }
  .audit-head strong { font-size: 13px; letter-spacing: 0.02em; }
  .doc-pill {
    font-size: 11px;
    font-weight: 700;
    padding: 3px 8px;
    border-radius: 5px;
    letter-spacing: 0.03em;
  }
  .doc-pill.READY { background: var(--ok-bg); color: var(--ok); }
  .doc-pill.FIXABLE { background: var(--warn-bg); color: var(--warn); }
  .doc-pill.RETAKE_REQUIRED, .doc-pill.MISSING { background: var(--bad-bg); color: var(--bad); }

  .check-row {
    display: grid;
    grid-template-columns: 20px 1fr auto;
    gap: 10px;
    align-items: start;
    padding: 8px 6px;
    border-bottom: 1px solid #F0F2F5;
    font-size: 12.5px;
  }
  .check-row:last-child { border-bottom: none; }
  .check-icon { margin-top: 2px; display: grid; place-items: center; }
  .check-rule { font-weight: 600; color: var(--ink); }
  .check-rem { font-size: 12px; color: var(--ink-3); margin-top: 2px; }
  .check-val { font-family: var(--mono); font-size: 11.5px; text-align: right; color: var(--ink-2); font-variant-numeric: tabular-nums; }
  .check-exp { font-size: 11px; color: var(--ink-3); display: block; margin-top: 1px; }

  /* Right inspector: Notice Diff + Live Agent Trace */
  .pane-right {
    background: var(--sheet);
    border-left: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .tabs {
    display: flex;
    border-bottom: 1px solid var(--line);
    padding: 0 12px;
    gap: 4px;
    flex-shrink: 0;
  }
  .tab {
    border: none;
    background: transparent;
    padding: 12px 10px 10px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--ink-3);
    cursor: pointer;
    border-bottom: 2px solid transparent;
  }
  .tab.active { color: var(--ink); border-bottom-color: var(--accent); }
  .inspector-body { flex: 1; overflow-y: auto; padding: 12px; }

  .diff-meta {
    font-family: var(--mono);
    font-size: 11px;
    color: var(--ink-3);
    padding: 8px 10px;
    background: var(--subtle);
    border: 1px solid var(--line);
    border-radius: 7px;
    margin-bottom: 10px;
    word-break: break-all;
  }
  .diff-box {
    font-family: var(--mono);
    font-size: 11.5px;
    line-height: 1.55;
    border: 1px solid var(--line);
    border-radius: 8px;
    overflow: hidden;
  }
  .dline { padding: 2px 10px; white-space: pre-wrap; word-break: break-word; }
  .dline.ctx { background: #FFFFFF; color: var(--ink-2); }
  .dline.hunk { background: #EEF2F7; color: #334155; font-weight: 600; }
  .dline.add { background: #ECFDF3; color: #14532D; }
  .dline.del { background: #FEF2F2; color: #7F1D1D; text-decoration: line-through; }

  .trace-item {
    border: 1px solid var(--line);
    border-radius: 8px;
    padding: 9px 10px;
    margin-bottom: 8px;
    background: var(--subtle);
    font-size: 12px;
  }
  .trace-top {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-family: var(--mono);
    font-weight: 700;
    font-size: 11.5px;
    color: var(--ink);
  }
  .trace-dur { color: var(--ink-3); font-weight: 500; }
  .trace-args { font-family: var(--mono); font-size: 11px; color: var(--ink-3); margin-top: 3px; }
  .trace-out { font-size: 11.5px; color: var(--ink-2); margin-top: 4px; }
  .trace-out.fail { color: var(--bad); font-weight: 600; }

  .step-toast {
    display: none;
    position: fixed;
    bottom: 18px;
    left: 50%;
    transform: translateX(-50%);
    background: var(--ink);
    color: #fff;
    padding: 10px 16px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 600;
    box-shadow: 0 10px 30px rgba(0,0,0,.22);
    z-index: 50;
  }
  .step-toast.show { display: inline-flex; align-items: center; gap: 8px; }
  .dl-btn { text-decoration: none; }
</style>
</head>
<body>

<header class="topbar">
  <div class="brand">
    <div class="brand-mark" aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
      </svg>
    </div>
    <span class="brand-title">FormReady</span>
    <span class="brand-sep">/</span>
    <span class="brand-sub">Local OpenClaw Document Workbench</span>
  </div>
  <div class="top-right">
    <span class="privacy-chip">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
      Local-only · No uploads
    </span>
    <span class="status-stamp" id="status-stamp">LOADING</span>
  </div>
</header>

<div class="scenario-bar" role="toolbar" aria-label="Demo scenarios and walkthrough">
  <button class="btn primary" id="walk-btn" onclick="runWalkthrough()">
    <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
    Play Guided Walkthrough
  </button>
  <span class="divider-v" aria-hidden="true"></span>
  <button class="btn" onclick="resetDemo('photo_bad','ssc')">SSC Notice v1 (Fixable PNG)</button>
  <button class="btn" onclick="resetDemo('photo_blurry','us-passport')">US Passport (Blurry Test)</button>
  <button class="btn" onclick="resetDemo('photo_dark_bg','us-passport')">US Passport (Dark BG Test)</button>
  <label class="btn" tabindex="0">
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
    Upload Photo
    <input type="file" id="upload-input" accept="image/*" onchange="uploadPhoto(this)" />
  </label>
  <span class="spacer"></span>
  <a class="btn quiet dl-btn" id="dl-top" style="display:none" download="photo_fixed.jpg">
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
    Download Fixed JPG
  </a>
</div>

<main class="shell">
  <!-- LEFT: Realistic OpenClaw Conversation Thread -->
  <section class="pane-chat" aria-label="OpenClaw agent conversation">
    <div class="pane-head">
      <h2>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
        Agent Thread
      </h2>
      <span class="pane-meta">OpenClaw preview</span>
    </div>
    <div class="chat-feed" id="chat-feed"></div>
    <div class="chat-actions">
      <button class="btn primary" onclick="doAction('/api/fix')">Auto-Fix Locally</button>
      <button class="btn ok" id="approve-btn" onclick="doAction('/api/approve')">Approve Staged</button>
      <button class="btn" onclick="doAction('/api/check')">Heartbeat Check</button>
      <button class="btn danger" onclick="doAction('/api/corrigendum')">Simulate Corrigendum #2</button>
    </div>
  </section>

  <!-- CENTER: Physical Application Dossier + Before/After Wipe Slider -->
  <section class="pane-center" aria-label="Document audit dossier">
    <article class="dossier">
      <div class="dossier-head">
        <div>
          <h1 id="notice-title">FormReady Dossier</h1>
          <div class="dossier-facts">
            <span>Version: <strong id="notice-version">—</strong></span>
            <span>Deadline: <strong id="notice-deadline">—</strong></span>
            <span>Parser confidence: <strong id="notice-conf">—</strong></span>
          </div>
        </div>
        <span class="status-stamp" id="dossier-stamp">NOT READY</span>
      </div>

      <div class="stage-section">
        <div class="stage-bar">
          <h3>Photo Inspection — Drag Slider to Compare</h3>
          <span class="stage-caption" id="stage-caption">Awaiting auto-fix</span>
        </div>
        <div class="wipe-wrap">
          <div class="wipe-frame" id="wipe-frame" aria-label="Before and after photo comparison">
            <img id="img-before" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E" alt="Original uploaded photo" />
            <div class="wipe-after" id="wipe-after">
              <img id="img-after" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E" alt="Auto-fixed compliant photo" />
            </div>
            <span class="wipe-label left">BEFORE</span>
            <span class="wipe-label right" id="after-label" style="display:none">FIXED</span>
            <div class="wipe-handle" id="wipe-handle" style="display:none">
              <div class="wipe-knob">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 3 12 9 6"/><polyline points="15 6 21 12 15 18"/></svg>
              </div>
            </div>
          </div>

          <div>
            <table class="spec-table">
              <thead>
                <tr><th>Metric</th><th>Original</th><th>Fixed Copy</th></tr>
              </thead>
              <tbody id="spec-tbody"></tbody>
            </table>

            <div class="sig-row" id="sig-row" style="display:none">
              <div class="sig-thumb"><img id="sig-before" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E" alt="Original signature" /></div>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#697386" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
              <div class="sig-thumb"><img id="sig-after" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E" alt="Staged signature" /></div>
            </div>
          </div>
        </div>
      </div>

      <div class="audit-section" id="audit-body"></div>
    </article>
  </section>

  <!-- RIGHT: Notice Diff & Live Tool-Call Trace -->
  <aside class="pane-right" aria-label="Notice diff and tool trace">
    <div class="tabs" role="tablist">
      <button class="tab active" id="tab-diff" onclick="switchTab('diff')">Watched Notice Diff</button>
      <button class="tab" id="tab-trace" onclick="switchTab('trace')">Agent Tool Trace</button>
    </div>
    <div class="inspector-body" id="panel-diff">
      <div class="diff-meta" id="diff-meta"></div>
      <div class="diff-box" id="diff-box"></div>
    </div>
    <div class="inspector-body" id="panel-trace" style="display:none"></div>
  </aside>
</main>

<div class="step-toast" id="toast"></div>

<script>
const ICONS = {
  ok: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#166534" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
  fix: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#92400E" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>',
  stop: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#991B1B" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="8" y1="8" x2="16" y2="16"/></svg>',
};

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function toast(text) {
  const el = document.getElementById('toast');
  el.textContent = text;
  el.classList.add('show');
  clearTimeout(window._toastT);
  window._toastT = setTimeout(() => el.classList.remove('show'), 2600);
}

function switchTab(name) {
  document.getElementById('tab-diff').classList.toggle('active', name === 'diff');
  document.getElementById('tab-trace').classList.toggle('active', name === 'trace');
  document.getElementById('panel-diff').style.display = name === 'diff' ? 'block' : 'none';
  document.getElementById('panel-trace').style.display = name === 'trace' ? 'block' : 'none';
}

/* Interactive Before/After Wipe Slider */
let wipePct = 50;
function applyWipe(pct) {
  wipePct = Math.max(2, Math.min(98, pct));
  document.getElementById('wipe-after').style.clipPath = `inset(0 0 0 ${wipePct}%)`;
  document.getElementById('wipe-handle').style.left = wipePct + '%';
}
(function initWipe() {
  const frame = document.getElementById('wipe-frame');
  let dragging = false;
  const move = (clientX) => {
    const rect = frame.getBoundingClientRect();
    applyWipe(((clientX - rect.left) / rect.width) * 100);
  };
  frame.addEventListener('pointerdown', (e) => { dragging = true; frame.setPointerCapture(e.pointerId); move(e.clientX); });
  frame.addEventListener('pointermove', (e) => { if (dragging) move(e.clientX); });
  frame.addEventListener('pointerup', () => { dragging = false; });
})();

function render(data) {
  const ready = data.status === 'READY';
  for (const id of ['status-stamp', 'dossier-stamp']) {
    const el = document.getElementById(id);
    el.className = 'status-stamp ' + data.status;
    el.textContent = ready ? 'READY' : 'NOT READY';
  }

  document.getElementById('notice-title').textContent = data.notice.title || 'FormReady Dossier';
  document.getElementById('notice-version').textContent = data.notice.version_label || 'v1';
  document.getElementById('notice-deadline').textContent = data.notice.deadline || 'Unspecified';
  document.getElementById('notice-conf').textContent = data.notice.confidence || 'high';
  document.getElementById('approve-btn').disabled = !data.has_staged;

  /* Chat thread */
  const feed = document.getElementById('chat-feed');
  feed.innerHTML = (data.chat || []).map(m => `
    <div class="msg ${esc(m.role)} ${esc(m.tone)}">
      <div class="msg-head"><span>${esc(m.title)}</span><span>${esc(m.time)}</span></div>
      <div class="msg-body">${esc(m.body)}</div>
      ${m.meta ? `<div class="msg-foot">${esc(m.meta)}</div>` : ''}
    </div>
  `).join('');
  feed.scrollTop = feed.scrollHeight;

  /* Before / After images */
  const imgs = data.images || {};
  document.getElementById('img-before').src = imgs.before_photo || '';
  const hasAfter = Boolean(imgs.after_photo);
  document.getElementById('img-after').src = hasAfter ? imgs.after_photo : '';
  document.getElementById('wipe-after').style.display = hasAfter ? 'block' : 'none';
  document.getElementById('wipe-handle').style.display = hasAfter ? 'block' : 'none';
  document.getElementById('after-label').style.display = hasAfter ? 'block' : 'none';
  document.getElementById('after-label').textContent = imgs.after_is_approved ? 'APPROVED' : 'STAGED FIX';
  document.getElementById('stage-caption').textContent = hasAfter
    ? `${imgs.after_meta.name} · ${imgs.after_meta.kb} KB`
    : 'No fixed copy staged yet';

  const dlTop = document.getElementById('dl-top');
  if (hasAfter) { dlTop.href = imgs.after_photo; dlTop.style.display = 'inline-flex'; }
  else { dlTop.style.display = 'none'; }

  /* Compact Before/After measurement table (real pixel/DPI/format from disk) */
  const pDoc = (data.report && data.report.documents && data.report.documents.photo) || { metadata: {} };
  const pm = pDoc.metadata || {};
  const bMeta = imgs.before_meta || {};
  const aMeta = imgs.after_meta || {};
  document.getElementById('spec-tbody').innerHTML = `
    <tr><td>File</td><td class="mono filename" title="${esc(bMeta.name || '')}">${esc(bMeta.name || '—')}</td><td class="mono filename" title="${esc(aMeta.name || '')}">${esc(aMeta.name || '—')}</td></tr>
    <tr><td>Size</td><td class="mono">${bMeta.kb != null ? bMeta.kb + ' KB' : '—'}</td><td class="mono">${aMeta.kb != null ? aMeta.kb + ' KB' : '—'}</td></tr>
    <tr><td>Format</td><td class="mono">${esc(bMeta.format || pm.format || '—')}</td><td class="mono">${esc(aMeta.format || '—')}</td></tr>
    <tr><td>Dims</td><td class="mono">${bMeta.width_px ? bMeta.width_px + '×' + bMeta.height_px : '—'}</td><td class="mono">${aMeta.width_px ? aMeta.width_px + '×' + aMeta.height_px : '—'}</td></tr>
    <tr><td>DPI</td><td class="mono">${esc(bMeta.dpi || '—')}</td><td class="mono">${esc(aMeta.dpi || '—')}</td></tr>
    <tr><td>Sharp</td><td class="mono">${pm.sharpness != null ? pm.sharpness : '—'}</td><td class="mono">${pm.sharpness != null ? (pm.sharpness >= 42 ? 'Clear' : 'Retake') : '—'}</td></tr>
  `;

  /* Signature thumbnails */
  const sigRow = document.getElementById('sig-row');
  if (imgs.before_sig) {
    sigRow.style.display = 'flex';
    document.getElementById('sig-before').src = imgs.before_sig;
    document.getElementById('sig-after').src = imgs.after_sig || imgs.before_sig;
  } else {
    sigRow.style.display = 'none';
  }

  /* Audit Ledger */
  const docs = (data.report && data.report.documents) || {};
  let auditHtml = '';
  for (const [docType, doc] of Object.entries(docs)) {
    auditHtml += `<div class="audit-group">
      <div class="audit-head">
        <strong>${esc(docType.toUpperCase())}</strong>
        <span class="doc-pill ${esc(doc.status)}">${esc(doc.status.replace('_',' '))}</span>
      </div>`;
    for (const c of doc.checks || []) {
      const icon = c.passed ? ICONS.ok : (c.fixable ? ICONS.fix : ICONS.stop);
      auditHtml += `<div class="check-row">
        <span class="check-icon">${icon}</span>
        <div>
          <div class="check-rule">${esc(c.rule)}</div>
          ${!c.passed && c.remediation ? `<div class="check-rem">${esc(c.remediation)}</div>` : ''}
        </div>
        <div class="check-val">${esc(c.actual)}<span class="check-exp">expected ${esc(c.expected)}</span></div>
      </div>`;
    }
    auditHtml += `</div>`;
  }
  document.getElementById('audit-body').innerHTML = auditHtml;

  /* Notice Diff panel */
  const shaNew = (data.current_notice_sha || '').slice(0, 16);
  const shaOld = data.prev_notice_sha ? data.prev_notice_sha.slice(0, 16) : null;
  document.getElementById('diff-meta').innerHTML = shaOld
    ? `SHA-256 changed<br/>old: ${esc(shaOld)}…<br/>new: ${esc(shaNew)}…`
    : `Snapshot SHA-256: ${esc(shaNew)}…<br/>No corrigendum detected yet.`;
  document.getElementById('diff-box').innerHTML = (data.notice_diff || [])
    .map(r => `<div class="dline ${esc(r.kind)}">${esc(r.text || ' ')}</div>`)
    .join('');

  /* Live Agent Tool Trace */
  document.getElementById('panel-trace').innerHTML = (data.trace || []).map(t => `
    <div class="trace-item">
      <div class="trace-top">
        <span>${esc(t.tool)}()</span>
        <span class="trace-dur">${esc(t.duration_ms)} ms · ${esc(t.time)}</span>
      </div>
      <div class="trace-args">${esc(t.args)}</div>
      <div class="trace-out ${t.ok ? '' : 'fail'}">${esc(t.outcome)}</div>
    </div>
  `).join('');

  if (shaOld) switchTab('diff');
}

async function fetchState() {
  const r = await fetch('/api/state');
  render(await r.json());
}
async function doAction(url) {
  const r = await fetch(url, { method: 'POST' });
  render(await r.json());
}
async function resetDemo(photoKey, mode) {
  const r = await fetch('/api/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_key: photoKey, mode })
  });
  render(await r.json());
  switchTab('diff');
}
async function uploadPhoto(input) {
  if (!input.files || !input.files[0]) return;
  const form = new FormData();
  form.append('photo', input.files[0]);
  const r = await fetch('/api/upload', { method: 'POST', body: form });
  render(await r.json());
  input.value = '';
  toast('Photo audited 100% locally');
}

const wait = (ms) => new Promise(r => setTimeout(r, ms));
async function runWalkthrough() {
  const btn = document.getElementById('walk-btn');
  btn.disabled = true;
  try {
    toast('Step 1/5 — Enrolling SSC Notice v1 with raw PNG');
    await resetDemo('photo_bad', 'ssc');
    await wait(1400);

    toast('Step 2/5 — Auto-fixing technical mismatches locally');
    await doAction('/api/fix');
    applyWipe(38);
    await wait(1700);

    toast('Step 3/5 — Approving staged copies (originals untouched)');
    await doAction('/api/approve');
    await wait(1400);

    toast('Step 4/5 — Heartbeat tick: unchanged notice stays NO_REPLY');
    await doAction('/api/check');
    await wait(1600);

    toast('Step 5/5 — Corrigendum #2 drops! READY → NOT READY + auto re-fix');
    await doAction('/api/corrigendum');
    applyWipe(50);
  } finally {
    btn.disabled = false;
  }
}

fetchState();
</script>
</body>
</html>
"""


class FormReadyHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict[str, Any], code: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _route_path(self) -> str:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if "__route" in qs and qs["__route"]:
            return qs["__route"][0]
        return parsed.path

    def do_GET(self) -> None:
        path = self._route_path()
        if path in {"", "/", "/index", "/api/index"}:
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == "/api/state":
            self._send_json(snapshot())
            return
        self._send_json({"error": "Not found", "path": path}, 404)

    def do_POST(self) -> None:
        path = self._route_path()
        if path == "/api/fix":
            self._send_json(run_fix())
            return
        if path == "/api/approve":
            self._send_json(run_approve())
            return
        if path == "/api/check":
            self._send_json(run_check(trigger_corrigendum=False))
            return
        if path == "/api/corrigendum":
            self._send_json(run_check(trigger_corrigendum=True))
            return
        if path == "/api/reset":
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            photo_key = body.get("photo_key", "photo_bad")
            if photo_key not in {"photo_bad", "photo_blurry", "photo_dark_bg"}:
                photo_key = "photo_bad"
            mode = body.get("mode", "ssc")
            self._send_json(reset_demo_state(photo_key=photo_key, mode=mode))
            return
        if path == "/api/upload":
            content_type = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in content_type:
                self._send_json({"error": "Expected multipart/form-data"}, 400)
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
            msg = BytesParser(policy=email_default_policy).parsebytes(header_bytes + raw_body)
            file_bytes: bytes | None = None
            filename = "upload.jpg"
            for part in msg.iter_parts():
                if part.get_param("name", header="content-disposition") == "photo":
                    filename = part.get_filename() or filename
                    file_bytes = part.get_payload(decode=True)
                    break
            if not file_bytes:
                self._send_json({"error": "Missing photo field"}, 400)
                return
            self._send_json(handle_custom_photo(file_bytes, filename))
            return
        self._send_json({"error": "Not found", "path": path}, 404)

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[FormReady Web] {fmt % args}", flush=True)


def main() -> None:
    port = 8080
    reset_demo_state("photo_bad", "ssc")
    server = ThreadingHTTPServer(("127.0.0.1", port), FormReadyHandler)
    print(f"FormReady live workbench running at http://127.0.0.1:{port} (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
