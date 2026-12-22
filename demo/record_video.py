"""Record a crisp 60-second 1080p Full HD MP4 demo video of FormReady.

Captures REAL live interactions from the running local workbench (http://127.0.0.1:8080)
with Playwright (Chrome/Edge channel), overlays clean editorial title/caption cards via
Pillow, and encodes a universally playable H.264 MP4 via ffmpeg.

Output:
    demo/formready_demo_60s.mp4
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_MP4 = ROOT / "demo" / "formready_demo_60s.mp4"
URL = "http://127.0.0.1:8080"
W, H = 1920, 1080
FPS = 30

# Architectural daylight palette matching FormReady UI
BG_DARK = (20, 32, 29)       # Deep archival forest ink
BG_DESK = (244, 245, 247)
ACCENT = (24, 62, 53)        # #183E35
GREEN = (34, 197, 94)
RED = (220, 38, 38)
WHITE = (255, 255, 255)
MUTED = (203, 213, 225)
GOLD = (251, 191, 36)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _load_mono(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in [
        r"C:\Windows\Fonts\cascadiacode.ttf",
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\cour.ttf",
    ]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return _load_font(size, bold=False)


def _draw_title_card(out_path: Path) -> None:
    img = Image.new("RGB", (W, H), BG_DARK)
    draw = ImageDraw.Draw(img)

    # Subtle geometric paper accent lines
    for i in range(0, W, 120):
        draw.line((i, 0, i, H), fill=(28, 44, 40), width=1)
    for j in range(0, H, 120):
        draw.line((0, j, W, j), fill=(28, 44, 40), width=1)

    # Brand badge box
    draw.rounded_rectangle((140, 225, 232, 317), radius=18, fill=ACCENT, outline=(62, 122, 106), width=2)
    draw.line((164, 273, 180, 289), fill=WHITE, width=7)
    draw.line((180, 289, 210, 253), fill=WHITE, width=7)

    f_title = _load_font(96, bold=True)
    f_sub = _load_font(40, bold=False)
    f_meta = _load_mono(26)
    f_tag = _load_font(24, bold=True)

    draw.text((262, 212), "FormReady", font=f_title, fill=WHITE)
    draw.text(
        (140, 380),
        "A 100% local, privacy-first OpenClaw agent that keeps",
        font=f_sub,
        fill=MUTED,
    )
    draw.text(
        (140, 438),
        "exam, job & visa forms Ready — even after corrigenda.",
        font=f_sub,
        fill=WHITE,
    )

    # Feature pills row
    pills = [
        ("No Cloud Uploads", GREEN),
        ("Auto-Fix Locally", WHITE),
        ("HEARTBEAT.md Watcher", GOLD),
        ("Honest Guardrails", WHITE),
    ]
    x = 140
    for label, color in pills:
        bbox = draw.textbbox((0, 0), label, font=f_tag)
        pw = (bbox[2] - bbox[0]) + 44
        draw.rounded_rectangle((x, 560, x + pw, 622), radius=10, fill=(30, 48, 43), outline=(66, 106, 94), width=2)
        draw.text((x + 22, 577), label, font=f_tag, fill=color)
        x += pw + 20

    # Bottom challenge metadata
    draw.line((140, 810, W - 140, 810), fill=(52, 76, 70), width=2)
    draw.text(
        (140, 845),
        "OpenClaw Challenge: Round 2  ·  Track: All I Want for Clawmas  ·  #openclawchallenge",
        font=f_meta,
        fill=MUTED,
    )
    draw.text(
        (140, 895),
        "github.com/Ayushgupta1715/formready",
        font=f_meta,
        fill=GREEN,
    )
    img.save(out_path, format="PNG")


def _draw_closing_card(out_path: Path) -> None:
    img = Image.new("RGB", (W, H), BG_DARK)
    draw = ImageDraw.Draw(img)

    for i in range(0, W, 120):
        draw.line((i, 0, i, H), fill=(28, 44, 40), width=1)

    f_h = _load_font(76, bold=True)
    f_sub = _load_font(34, bold=False)
    f_card_t = _load_mono(28)
    f_card_b = _load_font(23, bold=False)
    f_cta = _load_mono(34)

    draw.text((140, 175), "Built Native for OpenClaw", font=f_h, fill=WHITE)
    draw.text(
        (140, 275),
        "Drop the workspace files into ~/.openclaw/workspace/ — or run standalone locally.",
        font=f_sub,
        fill=MUTED,
    )

    items = [
        ("SOUL.md", "Calm, strict, privacy-first guardian persona"),
        ("AGENTS.md", "Non-destructive staging + approval gate"),
        ("HEARTBEAT.md", "Quiet polling: NO_REPLY when unchanged"),
        ("MEMORY.md", "Tracked forms & corrigendum history ledger"),
        ("SKILL.md", "ClawHub-ready reusable CLI skill"),
        ("6/6 pytest", "Zero warnings · impeccable detect []"),
    ]
    for idx, (title, desc) in enumerate(items):
        col = idx % 3
        row = idx // 3
        x0 = 140 + col * 555
        y0 = 385 + row * 175
        draw.rounded_rectangle((x0, y0, x0 + 520, y0 + 140), radius=14, fill=(28, 46, 41), outline=(62, 100, 90), width=2)
        draw.text((x0 + 28, y0 + 28), title, font=f_card_t, fill=GREEN)
        draw.text((x0 + 28, y0 + 78), desc, font=f_card_b, fill=WHITE)

    draw.rounded_rectangle((140, 795, W - 140, 915), radius=16, fill=ACCENT, outline=GREEN, width=2)
    draw.text((190, 833), "github.com/Ayushgupta1715/formready", font=f_cta, fill=WHITE)
    f_right = _load_font(24, bold=True)
    right_txt = "MIT · 100% Local · #openclawchallenge"
    rb = draw.textbbox((0, 0), right_txt, font=f_right)
    draw.text((W - 190 - (rb[2] - rb[0]), 840), right_txt, font=f_right, fill=GREEN)

    img.save(out_path, format="PNG")


def _overlay_caption(
    raw_png: Path,
    out_png: Path,
    step_badge: str,
    headline: str,
    subline: str,
    badge_color: tuple[int, int, int] = ACCENT,
) -> None:
    base = Image.open(raw_png).convert("RGB")
    if base.size != (W, H):
        base = base.resize((W, H), Image.Resampling.LANCZOS)

    # Reserve crisp bottom caption bar without hiding top bar or main dossier
    canvas = Image.new("RGB", (W, H), BG_DARK)
    # Fit live UI cleanly in top 938px
    ui_h = 938
    ui_scaled = base.resize((int(W * ui_h / H), ui_h), Image.Resampling.LANCZOS)
    ox = (W - ui_scaled.width) // 2
    canvas.paste(ui_scaled, (ox, 0))

    # Crisp divider line above caption bar
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, ui_h, W, H), fill=BG_DARK)
    draw.line((0, ui_h, W, ui_h), fill=badge_color, width=4)

    f_badge = _load_mono(20)
    f_head = _load_font(33, bold=True)
    f_sub = _load_font(22, bold=False)

    # Step badge pill
    bb = draw.textbbox((0, 0), step_badge, font=f_badge)
    bw = (bb[2] - bb[0]) + 32
    draw.rounded_rectangle((46, ui_h + 26, 46 + bw, ui_h + 70), radius=8, fill=badge_color)
    draw.text((62, ui_h + 36), step_badge, font=f_badge, fill=WHITE)

    # Headline & subline
    tx = 46 + bw + 28
    draw.text((tx, ui_h + 22), headline, font=f_head, fill=WHITE)
    draw.text((tx, ui_h + 72), subline, font=f_sub, fill=MUTED)

    canvas.save(out_png, format="PNG")


def _encode_video(clips: list[tuple[Path, float]], out_mp4: Path) -> None:
    """Build exact 60s H.264 MP4 with smooth crossfades between captioned frames."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")

    # Render each clip with ffmpeg concat demuxer (clean, crisp, rock-solid)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        seg_files: list[Path] = []
        for idx, (img_path, dur) in enumerate(clips):
            seg = tmp / f"seg_{idx:02d}.mp4"
            # Subtle fade in/out for polished pacing on key transitions
            fade = min(0.35, dur * 0.18)
            fade_out_start = max(0.0, dur - fade)
            vf = f"fade=t=in:st=0:d={fade:.2f},fade=t=out:st={fade_out_start:.2f}:d={fade:.2f},format=yuv420p"
            cmd = [
                ffmpeg, "-y",
                "-loop", "1", "-t", f"{dur:.3f}", "-i", str(img_path),
                "-vf", vf,
                "-r", str(FPS),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                str(seg),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            seg_files.append(seg)

        list_txt = tmp / "concat.txt"
        list_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_files), encoding="utf-8")

        subprocess.run(
            [
                ffmpeg, "-y",
                "-f", "concat", "-safe", "0", "-i", str(list_txt),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(out_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def capture_live_frames(work_dir: Path) -> list[tuple[Path, float]]:
    raw_dir = work_dir / "raw"
    cap_dir = work_dir / "cap"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cap_dir.mkdir(parents=True, exist_ok=True)

    title_png = cap_dir / "00_title.png"
    close_png = cap_dir / "09_close.png"
    _draw_title_card(title_png)
    _draw_closing_card(close_png)

    clips: list[tuple[Path, float]] = [(title_png, 6.0)]

    with sync_playwright() as p:
        # Use installed system Chrome (fast, reliable, zero extra downloads)
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(channel="msedge", headless=True)

        context = browser.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=1.333)
        page = context.new_page()
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(400)

        # Scene 1: Initial enroll (Notice v1 — bad PNG, NOT READY)
        page.click("button:has-text('SSC Notice v1')")
        page.wait_for_timeout(500)
        r1 = raw_dir / "01_enroll.png"
        c1 = cap_dir / "01_enroll.png"
        page.screenshot(path=str(r1))
        _overlay_caption(
            r1, c1,
            "STEP 1 · ENROLL",
            "Reads official notice & audits every doc locally",
            "Raw PNG (8.7 KB, 900×900, no DPI) & signature flagged NOT READY. Original files are never modified.",
            badge_color=RED,
        )
        clips.append((c1, 8.0))

        # Scene 2A: Auto-Fix Locally (staged copy + slider at 35%)
        page.click("button:has-text('Auto-Fix Locally')")
        page.wait_for_timeout(600)
        page.evaluate("applyWipe(35)")
        page.wait_for_timeout(200)
        r2 = raw_dir / "02_fix.png"
        c2 = cap_dir / "02_fix.png"
        page.screenshot(path=str(r2))
        _overlay_caption(
            r2, c2,
            "STEP 2 · AUTO-FIX",
            "Fixes format, crop, DPI & exact KB range — 100% offline",
            "Smart-cropped 900×900 PNG → 276×354 JPEG at 200 DPI (54.0 KB). Drag slider to verify before approving.",
            badge_color=(180, 83, 9),
        )
        clips.append((c2, 6.0))

        # Scene 2B: Slider swept further to reveal fixed copy clearly
        page.evaluate("applyWipe(72)")
        page.wait_for_timeout(200)
        r2b = raw_dir / "02b_wipe.png"
        c2b = cap_dir / "02b_wipe.png"
        page.screenshot(path=str(r2b))
        _overlay_caption(
            r2b, c2b,
            "STEP 2 · INSPECT",
            "Real Before / After wipe slider + exact metrics",
            "Originals stay safe until you approve. Fixed candidates live in vault/staged/<form_id>/.",
            badge_color=(180, 83, 9),
        )
        clips.append((c2b, 3.5))

        # Scene 3: Approve Staged -> READY
        page.click("button:has-text('Approve Staged')")
        page.wait_for_timeout(500)
        page.evaluate("applyWipe(50)")
        page.wait_for_timeout(150)
        r3 = raw_dir / "03_approve.png"
        c3 = cap_dir / "03_approve.png"
        page.screenshot(path=str(r3))
        _overlay_caption(
            r3, c3,
            "STEP 3 · APPROVE",
            "Human approval gate promotes files → Form is READY",
            "All photo, signature & ID PDF checks pass green. SHA-256 notice watcher is now live.",
            badge_color=(22, 101, 52),
        )
        clips.append((c3, 6.0))

        # Scene 4: Heartbeat check while unchanged -> NO_REPLY
        page.click("button:has-text('Heartbeat Check')")
        page.wait_for_timeout(500)
        r4 = raw_dir / "04_heartbeat.png"
        c4 = cap_dir / "04_heartbeat.png"
        page.screenshot(path=str(r4))
        _overlay_caption(
            r4, c4,
            "STEP 4 · HEARTBEAT",
            "OpenClaw HEARTBEAT.md stays silent when unchanged",
            "SHA-256 unchanged → returns NO_REPLY. Zero spam, minimal token usage.",
            badge_color=ACCENT,
        )
        clips.append((c4, 5.0))

        # Scene 5: Corrigendum #2 drops!
        page.click("button:has-text('Simulate Corrigendum #2')")
        page.wait_for_timeout(700)
        r5 = raw_dir / "05_corrigendum.png"
        c5 = cap_dir / "05_corrigendum.png"
        page.screenshot(path=str(r5))
        _overlay_caption(
            r5, c5,
            "STEP 5 · CORRIGENDUM",
            "Rule changed? Instant READY → NOT READY alert + diff",
            "Photo limit tightened 100 KB → 50 KB & white BG mandatory. FormReady auto-re-fixed photo into staging.",
            badge_color=RED,
        )
        clips.append((c5, 9.0))

        # Scene 6: Live Agent Tool Trace tab
        page.click("#tab-trace")
        page.wait_for_timeout(350)
        r6 = raw_dir / "06_trace.png"
        c6 = cap_dir / "06_trace.png"
        page.screenshot(path=str(r6))
        _overlay_caption(
            r6, c6,
            "UNDER THE HOOD",
            "Every local tool call traced with real ms timings",
            "parse_notice(), audit_form(), fix_image_document(), heartbeat.watch_check(), corrigendum_detected().",
            badge_color=ACCENT,
        )
        clips.append((c6, 5.0))

        # Scene 7: Honest guardrail (Blurry photo on US Passport 2x2 in preset)
        page.click("button:has-text('US Passport (Blurry Test)')")
        page.wait_for_timeout(550)
        r7 = raw_dir / "07_blurry.png"
        c7 = cap_dir / "07_blurry.png"
        page.screenshot(path=str(r7))
        _overlay_caption(
            r7, c7,
            "HONEST GUARDRAIL",
            "Never fakes blurry photos or cuts out bad backgrounds",
            "Global US Passport 2×2 in preset flags sharpness 2.2 (min 42) as RETAKE REQUIRED instead of guessing.",
            badge_color=RED,
        )
        clips.append((c7, 6.0))

        # Reset back cleanly to SSC v1 so user's live tab stays welcoming
        page.click("button:has-text('SSC Notice v1')")
        page.wait_for_timeout(200)
        browser.close()

    clips.append((close_png, 5.5))
    return clips


def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        clips = capture_live_frames(Path(tmpdir))
        total = sum(d for _, d in clips)
        print(f"Captured {len(clips)} scenes totaling {total:.1f}s. Encoding {OUT_MP4} ...")
        _encode_video(clips, OUT_MP4)
    size_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"DONE: {OUT_MP4} ({size_mb:.2f} MB, {total:.1f}s, {W}x{H} @ {FPS}fps)")


if __name__ == "__main__":
    main()
