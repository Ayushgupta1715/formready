"""Human-friendly Telegram / Discord / WhatsApp / terminal formatters."""

from __future__ import annotations

from typing import Any

from .models import AuditReport, FixResult

STATUS_BADGE = {
    "READY": "✅ READY",
    "NOT_READY": "❌ NOT READY",
    "FIXABLE": "🛠️ AUTO-FIXABLE",
    "RETAKE_REQUIRED": "⚠️ RETAKE NEEDED",
    "MISSING": "❓ MISSING",
}


def format_audit_report(report: AuditReport) -> str:
    lines: list[str] = []
    header = STATUS_BADGE.get(report.overall_status, report.overall_status)
    lines.append(f"📋 **FormReady Audit — `{report.form_id}`**")
    lines.append(f"Notice: {report.notice_title}")
    if report.version_label:
        lines.append(f"Version: {report.version_label}")
    if report.deadline:
        lines.append(f"Deadline: {report.deadline}")
    lines.append(f"Overall Status: **{header}**")
    lines.append("")

    for doc_type, doc in report.documents.items():
        badge = STATUS_BADGE.get(doc.status, doc.status)
        lines.append(f"**{doc_type.upper()}** — {badge}")
        if doc.file_path:
            lines.append(f"  File: `{doc.file_path}`")
        for chk in doc.checks:
            icon = "✅" if chk.passed else ("🛠️" if chk.fixable else "⛔")
            lines.append(f"  {icon} `{chk.rule}`: {chk.actual} (expected {chk.expected})")
            if not chk.passed and chk.remediation:
                lines.append(f"     ↳ {chk.remediation}")
        lines.append("")

    lines.append("🔒 Processed 100% locally. No files uploaded anywhere.")
    return "\n".join(lines).strip()


def format_fix_results(form_id: str, results: list[FixResult]) -> str:
    lines = [f"🛠️ **FormReady Local Auto-Fix — `{form_id}`**", ""]
    for res in results:
        lines.append(f"**{res.doc_type.upper()}**: `{res.before_status}` → `{res.after_status}`")
        for action in res.actions_taken:
            lines.append(f"  • {action}")
        if res.staged_path:
            lines.append(f"  • Staged copy: `{res.staged_path}` (original untouched)")
        for reason in res.blocked_reasons:
            lines.append(f"  ⛔ Needs manual action: {reason}")
        lines.append("")
    if any(r.staged_path for r in results):
        lines.append(f"Next step: Review staged files, then run `formready approve --id {form_id}`")
    return "\n".join(lines).strip()


def format_watch_event(event: dict[str, Any]) -> str:
    if event.get("error"):
        return (
            f"⚠️ **FormReady Notice Check Failed — `{event['form_id']}`**\n"
            f"Error: {event['error']} (failure #{event.get('consecutive_failures', 1)})\n"
            "Previous valid snapshot kept intact."
        )
    if not event.get("changed"):
        return "NO_REPLY"

    lines: list[str] = []
    title = event.get("notice_title", event["form_id"])
    ver = f" ({event['version_label']})" if event.get("version_label") else ""
    lines.append(f"🚨 **NOTICE UPDATED{ver} — `{event['form_id']}`**")
    lines.append(f"{title}")
    lines.append(
        f"Status Transition: **{event['prev_status']} → {event['new_status']}**"
    )
    if event.get("deadline"):
        lines.append(f"Deadline: {event['deadline']}")
    lines.append("")

    changes = event.get("changes", [])
    if changes:
        lines.append("**What Changed:**")
        for ch in changes:
            lines.append(f"  • {ch['summary']}")
    else:
        lines.append("**What Changed:** Notice text/hash changed (no parsed limit shift detected).")

    staged = event.get("staged_fixes", [])
    if staged:
        lines.append("")
        lines.append("**Auto-Fix Actions (100% Local):**")
        for fx in staged:
            if fx.get("staged_path"):
                lines.append(
                    f"  🛠️ `{fx['doc_type']}` re-fixed → `{fx['staged_path']}` "
                    f"({fx['before_status']} → {fx['after_status']})"
                )
            for blk in fx.get("blocked_reasons", []):
                lines.append(f"  ⛔ `{fx['doc_type']}` requires manual retake: {blk}")

    proj = event.get("projected_status")
    if proj == "READY" and event.get("new_status") != "READY":
        lines.append("")
        lines.append(
            f"✅ If you approve the staged file(s), your form returns to **READY**.\n"
            f"Reply/run: `formready approve --id {event['form_id']}`"
        )
    elif proj == "NOT_READY":
        lines.append("")
        lines.append("⚠️ Action needed before submitting — see blocked item(s) above.")

    return "\n".join(lines).strip()
