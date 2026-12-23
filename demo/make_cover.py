"""Generate a crisp 1000x420 DEV.to cover image for FormReady using the real app screenshot."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SHOT = ROOT / "demo" / "screenshots" / "03_corrigendum_alert_diff.png"
OUT = ROOT / "demo" / "screenshots" / "cover_1000x420.png"
W, H = 1000, 420

BG = (20, 32, 29)        # Deep archival forest ink
ACCENT = (24, 62, 53)    # #183E35
GREEN = (52, 211, 153)
WHITE = (255, 255, 255)
MUTED = (203, 213, 225)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = (
        [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
        if bold
        else [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _mono(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in [r"C:\Windows\Fonts\cascadiacode.ttf", r"C:\Windows\Fonts\consola.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return _font(size, False)


def main() -> None:
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    # Subtle architectural grid
    for x in range(0, W, 60):
        draw.line((x, 0, x, H), fill=(27, 43, 39), width=1)
    for y in range(0, H, 60):
        draw.line((0, y, W, y), fill=(27, 43, 39), width=1)

    # Left: Brand mark + headline + concise proof points
    draw.rounded_rectangle((46, 56, 92, 102), radius=10, fill=ACCENT, outline=GREEN, width=2)
    draw.line((58, 80, 66, 88), fill=WHITE, width=4)
    draw.line((66, 88, 81, 70), fill=WHITE, width=4)
    draw.text((108, 56), "FormReady", font=_font(38, bold=True), fill=WHITE)

    draw.text((46, 130), "Exam, job & visa forms", font=_font(30, bold=True), fill=WHITE)
    draw.text((46, 170), "that stay Ready — even", font=_font(30, bold=True), fill=WHITE)
    draw.text((46, 210), "after corrigenda.", font=_font(30, bold=True), fill=GREEN)

    draw.text(
        (46, 274),
        "100% local OpenClaw agent · Auto-fix",
        font=_font(16, bold=False),
        fill=MUTED,
    )
    draw.text(
        (46, 298),
        "Notice watcher · Honest guardrails",
        font=_font(16, bold=False),
        fill=MUTED,
    )

    pill_text = "All I Want for Clawmas · #openclawchallenge"
    f_pill = _mono(12)
    pb = draw.textbbox((0, 0), pill_text, font=f_pill)
    draw.rounded_rectangle((46, 342, 46 + (pb[2] - pb[0]) + 28, 378), radius=8, fill=ACCENT, outline=(66, 120, 104), width=1)
    draw.text((60, 353), pill_text, font=f_pill, fill=GREEN)

    # Right: Real live workbench screenshot framed with soft shadow
    shot = Image.open(SHOT).convert("RGB")
    target_w = 560
    target_h = int(shot.height * target_w / shot.width)
    shot_resized = shot.resize((target_w, target_h), Image.Resampling.LANCZOS)

    px, py = 414, 48
    # Soft drop shadow
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rounded_rectangle((px + 6, py + 12, px + target_w + 6, py + target_h + 12), radius=14, fill=(0, 0, 0, 140))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shadow).convert("RGB")

    # Rounded clip mask for screenshot
    mask = Image.new("L", (target_w, target_h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((0, 0, target_w - 1, target_h - 1), radius=12, fill=255)
    canvas.paste(shot_resized, (px, py), mask)

    border = ImageDraw.Draw(canvas)
    border.rounded_rectangle((px, py, px + target_w - 1, py + target_h - 1), radius=12, outline=(74, 114, 102), width=2)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(OUT, format="PNG", optimize=True)
    print(f"Saved cover image: {OUT} ({OUT.stat().st_size / 1024:.1f} KB, {W}x{H})")


if __name__ == "__main__":
    main()
