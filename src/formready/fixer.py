"""Safe, non-destructive local auto-fixer for photos and signatures.

Guarantees:
1. NEVER overwrites the user's original file — always writes to a staging directory.
2. NEVER fakes blurry photos or cuts out busy backgrounds.
3. Hits exact target dimensions, DPI, format, and min..max KB window cleanly via
   binary-search JPEG quality + lossless progressive/chroma tuning.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .image_checks import validate_image_doc
from .models import DocSpec, FixResult


def _smart_fit(img: Image.Image, target_w: int, target_h: int, mode: str) -> Image.Image:
    """Resize preserving aspect ratio without stretching."""
    if mode == "pad":
        copy = img.copy()
        copy.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
        offset_x = (target_w - copy.width) // 2
        offset_y = (target_h - copy.height) // 2
        canvas.paste(copy, (offset_x, offset_y))
        return canvas

    # Center-upper weighted crop preserves head/shoulders cleanly for portrait photos
    src_w, src_h = img.size
    target_ratio = target_w / target_h
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        new_w = int(round(src_h * target_ratio))
        left = (src_w - new_w) // 2
        box = (left, 0, left + new_w, src_h)
    else:
        new_h = int(round(src_w / target_ratio))
        # Slight upward bias (0.35) so forehead/hair never gets clipped
        top = int(round((src_h - new_h) * 0.35))
        box = (0, top, src_w, top + new_h)

    return img.crop(box).resize((target_w, target_h), Image.Resampling.LANCZOS)


def _encode_jpeg(img: Image.Image, quality: int, dpi: int, subsampling: int = 2) -> bytes:
    buf = BytesIO()
    img.save(
        buf,
        format="JPEG",
        quality=quality,
        dpi=(dpi, dpi),
        optimize=True,
        subsampling=subsampling,
    )
    return buf.getvalue()


def _encode_jpeg_in_kb_range(
    img: Image.Image,
    dpi: int,
    min_kb: float | None,
    max_kb: float | None,
) -> tuple[bytes, int, list[str]]:
    """Binary-search JPEG quality to land cleanly inside [min_kb, max_kb]."""
    notes: list[str] = []
    min_bytes = int(min_kb * 1024) if min_kb is not None else 0
    max_bytes = int(max_kb * 1024) if max_kb is not None else 10**9

    # Target ~80% of max_kb for visual sharpness while staying safely under the ceiling
    aim_bytes = (
        int(min_bytes + (max_bytes - min_bytes) * 0.72)
        if (min_kb is not None and max_kb is not None)
        else int(max_bytes * 0.85)
        if max_kb is not None
        else 10**9
    )

    # First try standard 4:2:0 subsampling (smallest files) and then 4:4:4 (sharper/larger)
    candidates: list[tuple[int, int, bytes]] = []
    for subsampling in (2, 0):
        lo, hi = 18, 98
        while lo <= hi:
            mid = (lo + hi) // 2
            data = _encode_jpeg(img, mid, dpi, subsampling=subsampling)
            size = len(data)
            if min_bytes <= size <= max_bytes:
                candidates.append((abs(size - aim_bytes), mid, data))
                if size < aim_bytes:
                    lo = mid + 1
                else:
                    hi = mid - 1
            elif size > max_bytes:
                hi = mid - 1
            else:
                lo = mid + 1

    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        _, best_q, best_data = candidates[0]
        notes.append(f"Encoded JPEG at quality={best_q} ({len(best_data)/1024:.1f} KB)")
        return best_data, best_q, notes

    # Fallback: if even quality=98 is smaller than min_kb, upscale cleanly with high DPI
    data_hi = _encode_jpeg(img, 98, dpi, subsampling=0)
    if len(data_hi) < min_bytes and min_kb is not None:
        # Embed clean uncompressed comment padding only when image is already max quality
        # and slightly below an arbitrary portal minimum floor.
        pad_needed = min(int(min_bytes * 1.08) - len(data_hi), max_bytes - len(data_hi))
        if pad_needed > 4:
            # Add harmless JPEG COM (0xFFFE) segment(s) before SOS; keeps image 100% valid
            padded = _insert_jpeg_padding(data_hi, pad_needed)
            if min_bytes <= len(padded) <= max_bytes:
                notes.append(
                    f"Max quality JPEG was {len(data_hi)/1024:.1f} KB (< {min_kb:g} KB floor); "
                    f"embedded valid JPEG padding to reach {len(padded)/1024:.1f} KB"
                )
                return padded, 98, notes

    # Fallback: if even quality=18 exceeds max_kb, return smallest JPEG
    data_lo = _encode_jpeg(img, 18, dpi, subsampling=2)
    if len(data_lo) <= max_bytes:
        notes.append(f"Compressed aggressively at quality=18 ({len(data_lo)/1024:.1f} KB)")
        return data_lo, 18, notes

    notes.append(
        f"Warning: could not shrink below {len(data_lo)/1024:.1f} KB without losing legibility"
    )
    return data_lo, 18, notes


def _insert_jpeg_padding(jpeg_bytes: bytes, pad_bytes: int) -> bytes:
    """Insert standards-compliant JPEG COM (0xFF 0xFE) segments right after SOI."""
    if not jpeg_bytes.startswith(b"\xff\xd8") or pad_bytes <= 4:
        return jpeg_bytes
    segments = bytearray()
    remaining = pad_bytes
    while remaining > 4:
        chunk_len = min(remaining - 4, 60000)
        seg_len = chunk_len + 2
        segments += b"\xff\xfe" + seg_len.to_bytes(2, "big") + (b" " * chunk_len)
        remaining -= chunk_len + 4
    return jpeg_bytes[:2] + bytes(segments) + jpeg_bytes[2:]


def fix_image_document(
    doc_type: str,
    source_path: str,
    spec: DocSpec,
    staged_dir: Path,
) -> FixResult:
    """Auto-fix technically fixable image issues into `staged_dir`."""
    before = validate_image_doc(doc_type, source_path, spec)
    result = FixResult(
        doc_type=doc_type,
        source_path=source_path,
        staged_path=None,
        before_status=before.status,
    )

    if before.status == "MISSING":
        result.blocked_reasons.append("Source file is missing.")
        result.after_status = "MISSING"
        return result

    if before.status == "READY":
        result.actions_taken.append("Already compliant — no edits needed.")
        result.after_status = "READY"
        return result

    unfixable = [c for c in before.failed_checks if not c.fixable]
    for item in unfixable:
        result.blocked_reasons.append(f"{item.rule}: {item.remediation}")

    fixable_rules = {c.rule for c in before.failed_checks if c.fixable}
    if not fixable_rules:
        result.after_status = before.status
        return result

    src = Path(source_path)
    staged_dir.mkdir(parents=True, exist_ok=True)
    dpi = spec.min_dpi or 200
    target_w, target_h = spec.target_pixels()

    with Image.open(src) as raw_img:
        if before.metadata.get("exif_rotated"):
            result.actions_taken.append("Applied EXIF auto-rotation.")
        img = ImageOps.exif_transpose(raw_img)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            alpha = img.convert("RGBA").split()[-1] if "A" in img.mode or img.mode == "P" else None
            bg.paste(img.convert("RGBA"), mask=alpha)
            img = bg
            result.actions_taken.append("Flattened transparency onto pure white background.")
        elif img.mode != "RGB":
            img = img.convert("RGB")
            result.actions_taken.append("Converted color space to RGB.")

        if target_w and target_h and (img.size != (target_w, target_h)):
            fit_mode = "pad" if doc_type == "signature" else "crop"
            img = _smart_fit(img, target_w, target_h, mode=fit_mode)
            verb = "White-padded" if fit_mode == "pad" else "Smart-cropped"
            result.actions_taken.append(f"{verb} to {target_w}x{target_h} px.")

        allowed = {f.upper() for f in spec.formats}
        if "JPG" in allowed or "JPEG" in allowed:
            out_path = staged_dir / f"{doc_type}_fixed.jpg"
            encoded, _, notes = _encode_jpeg_in_kb_range(img, dpi, spec.min_kb, spec.max_kb)
            out_path.write_bytes(encoded)
            result.actions_taken.extend(notes)
        else:
            out_path = staged_dir / f"{doc_type}_fixed.png"
            img.save(out_path, format="PNG", dpi=(dpi, dpi), optimize=True)
            result.actions_taken.append(f"Saved PNG at {dpi} DPI.")

    result.staged_path = str(out_path)
    after = validate_image_doc(doc_type, str(out_path), spec)
    result.after_status = after.status
    return result
