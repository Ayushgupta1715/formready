"""Autonomous notice watcher: detects corrigenda, re-audits docs, stages safe fixes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .fixer import fix_image_document
from .image_checks import audit_form
from .models import FixResult, NoticeSpec
from .notice_parser import parse_notice
from .vault import Vault, diff_notices


def check_form_for_updates(
    vault: Vault,
    form_id: str,
    auto_stage: bool = True,
) -> dict[str, Any]:
    """Check one enrolled form's notice source for hash/rule changes.

    Returns a structured event dictionary describing whether anything changed,
    the exact rule diff, previous vs. new readiness status, and any staged fixes.
    """
    record = vault.get_form(form_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if record.get("is_preset"):
        return {
            "form_id": form_id,
            "changed": False,
            "skipped": True,
            "reason": "Preset-based form has no remote/file notice to watch.",
            "status": record.get("last_status"),
        }

    old_spec = NoticeSpec.from_dict(record["notice_spec"])
    source = record["notice_source"]

    try:
        new_spec = parse_notice(source)
    except Exception as exc:
        record["consecutive_failures"] = int(record.get("consecutive_failures", 0)) + 1
        vault.update_form_record(form_id, record)
        return {
            "form_id": form_id,
            "changed": False,
            "error": str(exc),
            "consecutive_failures": record["consecutive_failures"],
            "alert_needed": record["consecutive_failures"] >= 3,
        }

    record["consecutive_failures"] = 0

    if new_spec.source_sha256 == old_spec.source_sha256:
        vault.update_form_record(form_id, record)
        return {
            "form_id": form_id,
            "changed": False,
            "status": record.get("last_status"),
            "checked_at": now,
        }

    changes = diff_notices(old_spec, new_spec)
    prev_status = record.get("last_status") or "UNKNOWN"
    new_report = audit_form(form_id, new_spec, record.get("docs", {}))

    staged_results: list[FixResult] = []
    if auto_stage and new_report.overall_status == "NOT_READY":
        staged_dir = vault.staged_dir(form_id)
        for doc_type, doc_audit in new_report.documents.items():
            if doc_audit.status in {"FIXABLE", "RETAKE_REQUIRED"} and doc_type in {"photo", "signature"}:
                spec = new_spec.docs[doc_type]
                res = fix_image_document(doc_type, doc_audit.file_path, spec, staged_dir)
                staged_results.append(res)
                if res.staged_path:
                    record.setdefault("staged_docs", {})[doc_type] = res.staged_path

    # Re-evaluate hypothetical readiness if staged files are approved
    merged_docs = dict(record.get("docs", {}))
    for doc_type, staged_path in record.get("staged_docs", {}).items():
        merged_docs[doc_type] = staged_path
    projected_report = audit_form(form_id, new_spec, merged_docs)

    record["notice_spec"] = new_spec.to_dict()
    record["last_status"] = new_report.overall_status
    record["last_report"] = new_report.to_dict()
    record.setdefault("history", []).append(
        {
            "at": now,
            "event": "corrigendum_detected",
            "old_sha256": old_spec.source_sha256[:12],
            "new_sha256": new_spec.source_sha256[:12],
            "changes": [c.to_dict() for c in changes],
            "transition": f"{prev_status} -> {new_report.overall_status}",
            "projected_after_approve": projected_report.overall_status,
        }
    )
    vault.update_form_record(form_id, record)

    return {
        "form_id": form_id,
        "notice_title": new_spec.title,
        "version_label": new_spec.version_label,
        "deadline": new_spec.deadline,
        "changed": True,
        "changes": [c.to_dict() for c in changes],
        "prev_status": prev_status,
        "new_status": new_report.overall_status,
        "projected_status": projected_report.overall_status,
        "report": new_report.to_dict(),
        "staged_fixes": [r.to_dict() for r in staged_results],
        "checked_at": now,
    }
