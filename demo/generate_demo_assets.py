"""Generate realistic synthetic demo assets locally (no external downloads, zero real PII)."""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _draw_crisp_portrait(
    size: tuple[int, int],
    bg_color: tuple[int, int, int],
    add_texture: bool = False,
) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, bg_color)
    draw = ImageDraw.Draw(img)

    if add_texture:
        rng = random.Random(42)
        for _ in range(int(w * h * 0.015)):
            x = rng.randint(0, w - 1)
            y = rng.randint(0, h - 1)
            c = rng.randint(15, 190)
            img.putpixel((x, y), (c, (c + 30) % 255, (c + 90) % 255))

    cx = w // 2
    # Shoulders & collared shirt (high contrast crisp lines for authentic sharpness)
    draw.ellipse((cx - int(w * 0.36), int(h * 0.62), cx + int(w * 0.36), int(h * 1.18)), fill=(28, 52, 92))
    draw.polygon(
        [
            (cx - int(w * 0.12), int(h * 0.63)),
            (cx, int(h * 0.78)),
            (cx + int(w * 0.12), int(h * 0.63)),
        ],
        fill=(242, 244, 248),
    )
    # Shirt stripes/texture lines
    for i in range(6):
        y = int(h * (0.72 + i * 0.04))
        draw.line((cx - int(w * 0.25), y, cx + int(w * 0.25), y), fill=(42, 74, 128), width=max(1, w // 220))

    # Neck
    draw.rectangle((cx - int(w * 0.08), int(h * 0.52), cx + int(w * 0.08), int(h * 0.66)), fill=(214, 168, 132))
    # Head
    draw.ellipse(
        (cx - int(w * 0.20), int(h * 0.18), cx + int(w * 0.20), int(h * 0.58)),
        fill=(226, 180, 144),
        outline=(110, 72, 48),
        width=max(2, w // 180),
    )
    # Hair
    draw.pieslice(
        (cx - int(w * 0.21), int(h * 0.14), cx + int(w * 0.21), int(h * 0.42)),
        start=180,
        end=360,
        fill=(28, 22, 20),
    )
    # Glasses & crisp facial features
    eye_y = int(h * 0.36)
    eye_dx = int(w * 0.075)
    r = max(4, w // 36)
    for sx in (-1, 1):
        ex = cx + sx * eye_dx
        draw.ellipse((ex - r, eye_y - r // 2, ex + r, eye_y + r // 2), fill=(245, 245, 245), outline=(25, 25, 25), width=max(1, w // 200))
        draw.ellipse((ex - r // 2, eye_y - r // 2, ex + r // 2, eye_y + r // 2), fill=(25, 20, 18))
        draw.rectangle(
            (ex - int(r * 1.4), eye_y - int(r * 0.9), ex + int(r * 1.4), eye_y + int(r * 0.9)),
            outline=(15, 15, 15),
            width=max(2, w // 180),
        )
    draw.line((cx - eye_dx + int(r * 1.4), eye_y, cx + eye_dx - int(r * 1.4), eye_y), fill=(15, 15, 15), width=max(2, w // 200))
    draw.arc((cx - int(w * 0.06), int(h * 0.44), cx + int(w * 0.06), int(h * 0.51)), start=10, end=170, fill=(135, 62, 55), width=max(2, w // 180))

    return img


def _draw_signature(size: tuple[int, int]) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, (252, 252, 252))
    draw = ImageDraw.Draw(img)
    pts = [
        (int(w * 0.08), int(h * 0.65)),
        (int(w * 0.17), int(h * 0.25)),
        (int(w * 0.24), int(h * 0.72)),
        (int(w * 0.35), int(h * 0.38)),
        (int(w * 0.46), int(h * 0.68)),
        (int(w * 0.58), int(h * 0.30)),
        (int(w * 0.68), int(h * 0.64)),
        (int(w * 0.80), int(h * 0.44)),
        (int(w * 0.92), int(h * 0.56)),
    ]
    draw.line(pts, fill=(18, 32, 96), width=max(3, h // 42), joint="curve")
    draw.line((int(w * 0.12), int(h * 0.78), int(w * 0.88), int(h * 0.74)), fill=(18, 32, 96), width=max(2, h // 70))
    return img


def _write_minimal_pdf(path: Path, title: str) -> None:
    """Write a valid, self-contained 1-page PDF with zero external tools."""
    content = f"BT /F1 18 Tf 72 720 Td ({title}) Tj 0 -30 Td (Mock Identity Document - Safe Demo Asset) Tj ET"
    objects = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        "3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        "4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(content)} >> stream\n{content}\nendstream endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj.encode("ascii"))
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(pdf))


def generate_all(output_dir: Path = ASSETS_DIR) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. Oversized, wrong-format (PNG), wrong-aspect-ratio (square), missing-DPI portrait
    #    Clean white background & crisp edges -> AUTO-FIXABLE to both v1 and v2 rules!
    bad_photo = _draw_crisp_portrait((900, 900), bg_color=(248, 248, 248))
    p1 = output_dir / "photo_oversized_wrong_format.png"
    bad_photo.save(p1, format="PNG")
    paths["photo_bad"] = p1

    # 2. Blurry photo -> FormReady MUST REFUSE to fake it (RETAKE_REQUIRED)
    blurry = _draw_crisp_portrait((276, 354), bg_color=(248, 248, 248)).filter(ImageFilter.GaussianBlur(radius=6))
    p2 = output_dir / "photo_blurry_retake.jpg"
    blurry.save(p2, format="JPEG", quality=92, dpi=(200, 200))
    paths["photo_blurry"] = p2

    # 3. Busy / dark background photo -> FormReady MUST flag background check honestly
    dark_bg = _draw_crisp_portrait((276, 354), bg_color=(60, 72, 95), add_texture=True)
    p3 = output_dir / "photo_dark_background.jpg"
    dark_bg.save(p3, format="JPEG", quality=92, dpi=(200, 200))
    paths["photo_dark_bg"] = p3

    # 4. Signature: oversized PNG with wrong DPI -> AUTO-FIXABLE cleanly
    sig = _draw_signature((680, 340))
    p4 = output_dir / "signature_raw.png"
    sig.save(p4, format="PNG")
    paths["signature_bad"] = p4

    # 5. Clean mock ID proof PDF (1 page, < 1 KB)
    p5 = output_dir / "mock_id_proof.pdf"
    _write_minimal_pdf(p5, "FormReady Sample ID Proof")
    paths["id_pdf"] = p5

    return paths


if __name__ == "__main__":
    generated = generate_all()
    print("Generated synthetic demo assets:")
    for key, p in generated.items():
        print(f"  - {key}: {p} ({p.stat().st_size / 1024:.1f} KB)")
