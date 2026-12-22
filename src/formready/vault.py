"""Local JSON vault, notice snapshot history, and semantic rule diff engine."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import AuditReport, NoticeSpec, RuleChange

DEFAULT_VAULT_DIR = Path("vault")


class Vault:
    """Manages local enrollment state and staged auto-fixed files."""

    def __init__(self, vault_dir: Path | str = DEFAULT_VAULT_DIR) -> None:
        self.root = Path(vault_dir)
        self.state_path = self.root / "state.json"
        self.staged_root = self.root / "staged"
        self.approved_root = self.root / "approved"

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.staged_root.mkdir(parents=True, exist_ok=True)
        self.approved_root.mkdir(parents=True, exist_ok=True)
        if not self.state_path.exists():
            self._write({"forms": {}})

    def _read(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {"forms": {}}
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _write(self, data: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def list_forms(self) -> dict[str, dict[str, Any]]:
        return self._read().get("forms", {})

    def get_form(self, form_id: str) -> dict[str, Any]:
        forms = self.list_forms()
        if form_id not in forms:
            raise KeyError(f"Form '{form_id}' is not enrolled in vault ({self.state_path}).")
        return forms[form_id]

    def upsert_form(
        self,
        form_id: str,
        notice_source: str,
        notice_spec: NoticeSpec,
        docs: dict[str, str],
        is_preset: bool = False,
        last_report: AuditReport | None = None,
    ) -> dict[str, Any]:
        self.ensure()
        data = self._read()
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        existing = data["forms"].get(form_id, {})
        record = {
            "form_id": form_id,
            "notice_source": notice_source,
            "is_preset": is_preset,
            "notice_spec": notice_spec.to_dict(),
            "docs": docs,
            "staged_docs": existing.get("staged_docs", {}),
            "last_status": last_report.overall_status if last_report else existing.get("last_status"),
            "last_report": last_report.to_dict() if last_report else existing.get("last_report"),
            "consecutive_failures": 0,
            "history": existing.get("history", []),
            "enrolled_at": existing.get("enrolled_at", now),
            "updated_at": now,
        }
        data["forms"][form_id] = record
        self._write(data)
        return record

    def update_form_record(self, form_id: str, record: dict[str, Any]) -> None:
        self.ensure()
        data = self._read()
        record["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        data["forms"][form_id] = record
        self._write(data)

    def staged_dir(self, form_id: str) -> Path:
        return self.staged_root / form_id

    def approve_staged(self, form_id: str) -> list[str]:
        """Promote staged auto-fixed files into vault/approved/<form_id>/ and update active refs.

        Originals stay untouched on disk.
        """
        record = self.get_form(form_id)
        staged_docs: dict[str, str] = record.get("staged_docs", {})
        if not staged_docs:
            return []

        dest_dir = self.approved_root / form_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        promoted: list[str] = []

        for doc_type, staged_path_str in list(staged_docs.items()):
            src = Path(staged_path_str)
            if not src.exists():
                continue
            dest = dest_dir / src.name
            shutil.copy2(src, dest)
            record["docs"][doc_type] = str(dest)
            promoted.append(f"{doc_type} -> {dest}")

        record["staged_docs"] = {}
        record.setdefault("history", []).append(
            {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "event": "approved_staged",
                "details": promoted,
            }
        )
        self.update_form_record(form_id, record)
        return promoted


def diff_notices(old: NoticeSpec, new: NoticeSpec) -> list[RuleChange]:
    """Compute human-readable semantic differences between two NoticeSpec snapshots."""
    changes: list[RuleChange] = []

    if old.version_label != new.version_label and new.version_label:
        changes.append(
            RuleChange(
                scope="version_label",
                old_value=old.version_label,
                new_value=new.version_label,
                summary=f"Notice version updated: {old.version_label or 'initial'} → {new.version_label}",
            )
        )

    if old.deadline != new.deadline and (old.deadline or new.deadline):
        changes.append(
            RuleChange(
                scope="deadline",
                old_value=old.deadline,
                new_value=new.deadline,
                summary=f"Deadline changed: {old.deadline or 'unset'} → {new.deadline or 'unset'}",
            )
        )

    watched_fields = [
        ("formats", "accepted format"),
        ("min_kb", "min KB"),
        ("max_kb", "max KB"),
        ("width_px", "width (px)"),
        ("height_px", "height (px)"),
        ("width_cm", "width (cm)"),
        ("height_cm", "height (cm)"),
        ("width_in", "width (in)"),
        ("height_in", "height (in)"),
        ("min_dpi", "min DPI"),
        ("require_white_background", "white background mandatory"),
        ("require_light_background", "light background required"),
        ("max_pages", "max PDF pages"),
    ]

    all_doc_types = sorted(set(old.docs) | set(new.docs))
    for doc_type in all_doc_types:
        old_doc = old.docs.get(doc_type)
        new_doc = new.docs.get(doc_type)
        if old_doc and not new_doc:
            changes.append(
                RuleChange(
                    scope=f"{doc_type}",
                    old_value="required",
                    new_value="removed",
                    summary=f"{doc_type}: section removed in updated notice",
                )
            )
            continue
        if new_doc and not old_doc:
            changes.append(
                RuleChange(
                    scope=f"{doc_type}",
                    old_value="absent",
                    new_value="required",
                    summary=f"{doc_type}: NEW document requirement added",
                )
            )
            continue
        assert old_doc is not None and new_doc is not None
        for attr, label in watched_fields:
            ov = getattr(old_doc, attr)
            nv = getattr(new_doc, attr)
            if ov != nv:
                changes.append(
                    RuleChange(
                        scope=f"{doc_type}.{attr}",
                        old_value=ov,
                        new_value=nv,
                        summary=f"{doc_type} {label}: {ov} → {nv}",
                    )
                )

    return changes
