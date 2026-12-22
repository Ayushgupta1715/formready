"""Command-line interface for FormReady (used directly and via OpenClaw SKILL.md)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .fixer import fix_image_document
from .formatter import format_audit_report, format_fix_results, format_watch_event
from .image_checks import audit_form
from .models import FixResult, NoticeSpec
from .notice_parser import PRESETS, get_preset, parse_notice
from .vault import DEFAULT_VAULT_DIR, Vault
from .watcher import check_form_for_updates


def _ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="formready",
        description="Local, privacy-first exam/job/visa form readiness & corrigendum watcher.",
    )
    parser.add_argument(
        "--vault",
        default=str(DEFAULT_VAULT_DIR),
        help="Path to local FormReady vault directory (default: ./vault).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-presets", help="List built-in global exam/passport/visa presets.")

    p_add = sub.add_parser("watch-add", help="Enroll a form with its notice and local documents.")
    p_add.add_argument("--id", required=True, help="Short form identifier (e.g. ssc-2026).")
    src = p_add.add_mutually_exclusive_group(required=True)
    src.add_argument("--notice", help="Local notice path (.txt/.md/.html/.pdf) or HTTP(S) URL.")
    src.add_argument("--preset", help="Built-in preset name (see `list-presets`).")
    p_add.add_argument("--photo", help="Path to passport-style photo.")
    p_add.add_argument("--signature", help="Path to scanned signature image.")
    p_add.add_argument("--id-doc", dest="id_doc", help="Path to ID proof / certificate PDF.")
    p_add.add_argument("--format", choices=["telegram", "json"], default="telegram")

    p_audit = sub.add_parser("audit", help="Audit an enrolled form's documents against its notice.")
    p_audit.add_argument("--id", required=True)
    p_audit.add_argument("--format", choices=["telegram", "json"], default="telegram")

    p_fix = sub.add_parser("fix", help="Auto-fix technically fixable issues into vault/staged/.")
    p_fix.add_argument("--id", required=True)
    p_fix.add_argument("--format", choices=["telegram", "json"], default="telegram")

    p_watch = sub.add_parser("watch-check", help="Check watched notice(s) for corrigendum changes.")
    target = p_watch.add_mutually_exclusive_group(required=True)
    target.add_argument("--id", help="Check a single enrolled form.")
    target.add_argument("--all", action="store_true", help="Check all enrolled forms.")
    p_watch.add_argument("--auto-stage", action="store_true", help="Auto-stage fixes on change.")
    p_watch.add_argument("--quiet-if-clean", action="store_true", help="Print NO_REPLY when unchanged.")
    p_watch.add_argument("--format", choices=["telegram", "json"], default="telegram")

    p_approve = sub.add_parser("approve", help="Promote approved staged fixes into vault/approved/.")
    p_approve.add_argument("--id", required=True)

    sub.add_parser("status", help="Show summary of all enrolled forms in the local vault.")
    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdout()
    parser = _build_parser()
    args = parser.parse_args(argv)
    vault = Vault(args.vault)

    if args.command == "list-presets":
        for key, spec in sorted(PRESETS.items()):
            print(f"- {key}: {spec.title}")
            for doc_type, dspec in spec.docs.items():
                kb = f"{dspec.min_kb or 0:g}-{dspec.max_kb:g} KB" if dspec.max_kb else "any size"
                print(f"    • {doc_type}: {'/'.join(dspec.formats)}, {kb}")
        return 0

    if args.command == "watch-add":
        if args.preset:
            notice_spec = get_preset(args.preset)
            notice_source = f"preset:{args.preset}"
            is_preset = True
        else:
            notice_spec = parse_notice(args.notice)
            notice_source = args.notice
            is_preset = False

        docs: dict[str, str] = {}
        if args.photo:
            docs["photo"] = str(Path(args.photo).resolve())
        if args.signature:
            docs["signature"] = str(Path(args.signature).resolve())
        if args.id_doc:
            docs["id_doc"] = str(Path(args.id_doc).resolve())

        report = audit_form(args.id, notice_spec, docs)
        vault.upsert_form(
            form_id=args.id,
            notice_source=notice_source,
            notice_spec=notice_spec,
            docs=docs,
            is_preset=is_preset,
            last_report=report,
        )
        if args.format == "json":
            print(json.dumps({"notice": notice_spec.to_dict(), "report": report.to_dict()}, indent=2))
        else:
            print(format_audit_report(report))
        return 0

    if args.command == "audit":
        record = vault.get_form(args.id)
        notice_spec = NoticeSpec.from_dict(record["notice_spec"])
        report = audit_form(args.id, notice_spec, record.get("docs", {}))
        record["last_status"] = report.overall_status
        record["last_report"] = report.to_dict()
        vault.update_form_record(args.id, record)
        if args.format == "json":
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(format_audit_report(report))
        return 0

    if args.command == "fix":
        record = vault.get_form(args.id)
        notice_spec = NoticeSpec.from_dict(record["notice_spec"])
        staged_dir = vault.staged_dir(args.id)
        results: list[FixResult] = []
        for doc_type, doc_spec in notice_spec.docs.items():
            file_path = record.get("docs", {}).get(doc_type, "")
            if not file_path or doc_type == "id_doc":
                continue
            res = fix_image_document(doc_type, file_path, doc_spec, staged_dir)
            results.append(res)
            if res.staged_path:
                record.setdefault("staged_docs", {})[doc_type] = res.staged_path
        vault.update_form_record(args.id, record)
        if args.format == "json":
            print(json.dumps([r.to_dict() for r in results], indent=2))
        else:
            print(format_fix_results(args.id, results))
        return 0

    if args.command == "watch-check":
        ids = list(vault.list_forms().keys()) if args.all else [args.id]
        events = [check_form_for_updates(vault, fid, auto_stage=args.auto_stage) for fid in ids]
        if args.format == "json":
            print(json.dumps(events, indent=2))
            return 0

        alerts = [format_watch_event(e) for e in events if e.get("changed") or e.get("alert_needed")]
        if not alerts:
            if args.quiet_if_clean:
                print("NO_REPLY")
            else:
                print("All watched notices unchanged. Every status remains up to date.")
        else:
            print("\n\n---\n\n".join(alerts))
        return 0

    if args.command == "approve":
        promoted = vault.approve_staged(args.id)
        if not promoted:
            print(f"No staged fixes waiting for '{args.id}'.")
            return 0
        record = vault.get_form(args.id)
        notice_spec = NoticeSpec.from_dict(record["notice_spec"])
        report = audit_form(args.id, notice_spec, record.get("docs", {}))
        record["last_status"] = report.overall_status
        record["last_report"] = report.to_dict()
        vault.update_form_record(args.id, record)
        print(f"✅ Promoted staged files for `{args.id}` (originals kept untouched):")
        for item in promoted:
            print(f"  • {item}")
        print()
        print(format_audit_report(report))
        return 0

    if args.command == "status":
        forms = vault.list_forms()
        if not forms:
            print("Vault is empty. Enroll a form with `formready watch-add`.")
            return 0
        for fid, rec in forms.items():
            pending = len(rec.get("staged_docs", {}))
            ver = rec.get("notice_spec", {}).get("version_label") or "v1"
            dl = rec.get("notice_spec", {}).get("deadline") or "unspecified"
            print(
                f"- {fid}: status={rec.get('last_status', 'UNKNOWN')} | version={ver} "
                f"| deadline={dl} | pending_staged={pending}"
            )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
