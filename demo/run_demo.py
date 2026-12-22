"""One-command interactive demo of the full FormReady lifecycle.

Shows judges in ~3 seconds:
1. Enrolling SSC Notice v1 with wrong-format/oversized PNG photo + raw signature + ID PDF.
2. Auto-fixing technical errors locally into vault/staged/ (originals untouched) -> READY.
3. Proving honest guardrails: blurry photo & dark-background photo are REFUSED (RETAKE_REQUIRED).
4. Dropping Corrigendum #2 into the watched notice file!
5. Heartbeat `watch-check` detects rule change -> READY -> NOT READY -> auto-re-fixes -> projected READY!
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from demo.generate_demo_assets import generate_all  # noqa: E402
from formready.cli import main as cli_main  # noqa: E402


def _banner(step: str) -> None:
    print("\n" + "=" * 72)
    print(step)
    print("=" * 72)


def run() -> None:
    demo_dir = ROOT / "demo"
    live_dir = demo_dir / "live_notice"
    vault_dir = demo_dir / "demo_vault"

    if live_dir.exists():
        shutil.rmtree(live_dir)
    if vault_dir.exists():
        shutil.rmtree(vault_dir)
    live_dir.mkdir(parents=True, exist_ok=True)

    assets = generate_all()
    live_notice = live_dir / "ssc_live_notice.txt"
    shutil.copy2(demo_dir / "notices" / "ssc_notice_v1.txt", live_notice)

    _banner("STEP 1 — Enroll SSC Notice v1 with raw local documents")
    cli_main([
        "--vault", str(vault_dir),
        "watch-add",
        "--id", "ssc-2026",
        "--notice", str(live_notice),
        "--photo", str(assets["photo_bad"]),
        "--signature", str(assets["signature_bad"]),
        "--id-doc", str(assets["id_pdf"]),
    ])

    _banner("STEP 2 — Auto-fix technical errors locally (originals untouched)")
    cli_main(["--vault", str(vault_dir), "fix", "--id", "ssc-2026"])

    _banner("STEP 3 — User approves staged files -> Form becomes READY")
    cli_main(["--vault", str(vault_dir), "approve", "--id", "ssc-2026"])

    _banner("STEP 4 — Heartbeat check while notice is unchanged (should print NO_REPLY)")
    cli_main([
        "--vault", str(vault_dir),
        "watch-check", "--all", "--auto-stage", "--quiet-if-clean",
    ])

    _banner("STEP 5 — Corrigendum #2 arrives! (Photo max 100KB -> 50KB + White BG mandatory)")
    shutil.copy2(demo_dir / "notices" / "ssc_notice_v2_corrigendum.txt", live_notice)
    cli_main([
        "--vault", str(vault_dir),
        "watch-check", "--all", "--auto-stage", "--quiet-if-clean",
    ])

    _banner("STEP 6 — Honest Guardrail Test: Blurry photo is REFUSED (never faked!)")
    cli_main([
        "--vault", str(vault_dir),
        "watch-add",
        "--id", "blur-guardrail-test",
        "--preset", "us-passport",
        "--photo", str(assets["photo_blurry"]),
    ])

    _banner("STEP 7 — Global Preset Test: Dark background flagged for retake")
    cli_main([
        "--vault", str(vault_dir),
        "watch-add",
        "--id", "dark-bg-test",
        "--preset", "us-passport",
        "--photo", str(assets["photo_dark_bg"]),
    ])


if __name__ == "__main__":
    run()
