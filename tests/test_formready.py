"""Automated pytest suite for FormReady."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PIL import Image

from demo.generate_demo_assets import generate_all
from formready.fixer import fix_image_document
from formready.image_checks import audit_form, validate_image_doc
from formready.notice_parser import get_preset, parse_notice, parse_notice_text
from formready.vault import Vault, diff_notices
from formready.watcher import check_form_for_updates

NOTICES_DIR = Path(__file__).resolve().parents[1] / "demo" / "notices"


@pytest.fixture()
def demo_assets(tmp_path: Path) -> dict[str, Path]:
    return generate_all(output_dir=tmp_path / "assets")


def test_parse_ssc_v1_and_v2_corrigendum() -> None:
    v1 = parse_notice(str(NOTICES_DIR / "ssc_notice_v1.txt"))
    v2 = parse_notice(str(NOTICES_DIR / "ssc_notice_v2_corrigendum.txt"))

    assert v1.confidence == "high"
    assert v1.docs["photo"].min_kb == 50
    assert v1.docs["photo"].max_kb == 100
    assert v1.docs["photo"].require_white_background is False

    assert v2.version_label == "Corrigendum #2"
    assert v2.docs["photo"].min_kb == 20
    assert v2.docs["photo"].max_kb == 50
    assert v2.docs["photo"].require_white_background is True

    changes = diff_notices(v1, v2)
    scopes = {c.scope for c in changes}
    assert "deadline" in scopes
    assert "photo.min_kb" in scopes
    assert "photo.max_kb" in scopes
    assert "photo.require_white_background" in scopes
    assert "signature.max_kb" in scopes


def test_parse_html_notice() -> None:
    html_notice = """
    <html><body>
      <h1>Visa Photo Portal</h1>
      <h2>Photograph Requirements</h2>
      <p>Format: JPEG. Size: 50 KB to 200 KB. Dimensions: 600 x 600 px. 300 DPI. Plain white background mandatory.</p>
    </body></html>
    """
    spec = parse_notice_text(html_notice)
    assert "photo" in spec.docs
    photo = spec.docs["photo"]
    assert photo.width_px == 600 and photo.height_px == 600
    assert photo.min_dpi == 300
    assert photo.require_white_background is True


def test_autofix_hits_exact_kb_range_and_never_overwrites_original(
    demo_assets: dict[str, Path], tmp_path: Path
) -> None:
    original = demo_assets["photo_bad"]
    original_bytes = original.read_bytes()

    v1 = parse_notice(str(NOTICES_DIR / "ssc_notice_v1.txt"))
    photo_spec = v1.docs["photo"]

    before = validate_image_doc("photo", str(original), photo_spec)
    assert before.status == "FIXABLE"

    res = fix_image_document("photo", str(original), photo_spec, tmp_path / "staged")
    assert res.staged_path is not None
    assert res.after_status == "READY"
    assert original.read_bytes() == original_bytes  # Original untouched!

    staged = Path(res.staged_path)
    kb = staged.stat().st_size / 1024
    assert 50 <= kb <= 100
    with Image.open(staged) as img:
        assert img.format == "JPEG"
        assert img.size == (276, 354)


def test_blurry_photo_is_honestly_refused(demo_assets: dict[str, Path], tmp_path: Path) -> None:
    spec = get_preset("us-passport").docs["photo"]
    audit = validate_image_doc("photo", str(demo_assets["photo_blurry"]), spec)
    assert audit.status == "RETAKE_REQUIRED"
    assert any(c.rule == "sharpness" and not c.passed and not c.fixable for c in audit.checks)

    res = fix_image_document("photo", str(demo_assets["photo_blurry"]), spec, tmp_path / "staged")
    assert res.after_status == "RETAKE_REQUIRED"
    assert res.blocked_reasons


def test_dark_background_flagged_for_retake(demo_assets: dict[str, Path]) -> None:
    spec = get_preset("us-passport").docs["photo"]
    audit = validate_image_doc("photo", str(demo_assets["photo_dark_bg"]), spec)
    assert audit.status == "RETAKE_REQUIRED"
    assert any(c.rule == "background_white" and not c.passed for c in audit.checks)


def test_corrigendum_watch_triggers_ready_to_not_ready_and_stages_fix(
    demo_assets: dict[str, Path], tmp_path: Path
) -> None:
    live_notice = tmp_path / "live_notice.txt"
    shutil.copy2(NOTICES_DIR / "ssc_notice_v1.txt", live_notice)
    vault = Vault(tmp_path / "vault")

    v1 = parse_notice(str(live_notice))
    docs = {
        "photo": str(demo_assets["photo_bad"]),
        "signature": str(demo_assets["signature_bad"]),
        "id_doc": str(demo_assets["id_pdf"]),
    }
    vault.upsert_form("ssc-test", str(live_notice), v1, docs, last_report=audit_form("ssc-test", v1, docs))

    # Fix & approve for v1 -> READY
    for dt in ("photo", "signature"):
        fx = fix_image_document(dt, docs[dt], v1.docs[dt], vault.staged_dir("ssc-test"))
        assert fx.staged_path is not None
        rec = vault.get_form("ssc-test")
        rec.setdefault("staged_docs", {})[dt] = fx.staged_path
        vault.update_form_record("ssc-test", rec)

    vault.approve_staged("ssc-test")
    rec = vault.get_form("ssc-test")
    rep_ready = audit_form("ssc-test", v1, rec["docs"])
    assert rep_ready.overall_status == "READY"
    rec["last_status"] = rep_ready.overall_status
    vault.update_form_record("ssc-test", rec)

    # Unchanged check -> no alert
    unchanged = check_form_for_updates(vault, "ssc-test", auto_stage=True)
    assert unchanged["changed"] is False

    # Corrigendum #2 drops!
    shutil.copy2(NOTICES_DIR / "ssc_notice_v2_corrigendum.txt", live_notice)
    event = check_form_for_updates(vault, "ssc-test", auto_stage=True)
    assert event["changed"] is True
    assert event["prev_status"] == "READY"
    assert event["new_status"] == "NOT_READY"
    assert event["projected_status"] == "READY"
    assert len(event["staged_fixes"]) >= 1
