"""Pure-Python / Pillow local document & image quality checks.

No cloud uploads, no OpenCV/NumPy dependency — runs cleanly on any Python 3.10+ install.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter, ImageOps, ImageStat

from .models import AuditReport, CheckItem, DocSpec, DocumentAudit, NoticeSpec

# Calibrated thresholds on 256px max-edge grayscale copy with discrete Laplacian kernel
LAPLACIAN_KERNEL = ImageFilter.Kernel(
    size=(3, 3),
    kernel=[0, 1, 0, 1, -4, 1, 0, 1, 0],
    scale=1,
    offset=128,
)
BLUR_VARIANCE_THRESHOLD = 42.0  # Below this = noticeably blurry / out-of-focus


def file_size_kb(path: Path) -> float:
    return path.stat().st_size / 1024.0


def _read_dpi(img: Image.Image) -> tuple[float | None, float | None]:
    dpi = img.info.get("dpi")
    if isinstance(dpi, tuple) and len(dpi) == 2:
        try:
            x, y = float(dpi[0]), float(dpi[1])
            if x > 0 and y > 0:
                return x, y
        except (TypeError, ValueError):
            return None, None
    return None, None


def _has_exif_rotation(img: Image.Image) -> bool:
    try:
        exif = img.getexif()
        orientation = exif.get(274, 1)  # 274 = Orientation tag
        return orientation not in (None, 1)
    except Exception:
        return False


def _iter_pixels(img: Image.Image) -> list[Any]:
    """Return pixel sequence compatible across Pillow 10–14+."""
    if hasattr(img, "get_flattened_data"):
        return list(img.get_flattened_data())
    return list(img.getdata())


def compute_sharpness(img: Image.Image) -> float:
    """Estimate image sharpness via variance of a 3x3 Laplacian filter.

    Trims the 2-px border after convolution so filter edge-padding never creates
    a false variance floor.
    """
    gray = img.convert("L")
    gray.thumbnail((256, 256), Image.Resampling.LANCZOS)
    edges = gray.filter(LAPLACIAN_KERNEL)
    w, h = edges.size
    if w > 8 and h > 8:
        edges = edges.crop((2, 2, w - 2, h - 2))
    stat = ImageStat.Stat(edges)
    return float(stat.var[0])


def analyze_background(img: Image.Image) -> dict[str, float]:
    """Sample top/left/right border strips to measure background brightness & uniformity."""
    rgb = img.convert("RGB")
    rgb.thumbnail((300, 300), Image.Resampling.LANCZOS)
    w, h = rgb.size
    band_w = max(8, w // 10)
    band_h = max(8, h // 10)

    strips = [
        rgb.crop((0, 0, w, band_h)),             # top edge
        rgb.crop((0, 0, band_w, int(h * 0.65))),  # upper-left edge
        rgb.crop((w - band_w, 0, w, int(h * 0.65))),  # upper-right edge
    ]
    pixels: list[tuple[int, int, int]] = []
    for strip in strips:
        pixels.extend(_iter_pixels(strip))

    n = max(1, len(pixels))
    mean_r = sum(p[0] for p in pixels) / n
    mean_g = sum(p[1] for p in pixels) / n
    mean_b = sum(p[2] for p in pixels) / n
    mean_luma = (0.299 * mean_r) + (0.587 * mean_g) + (0.114 * mean_b)

    # Color spread across sampled background pixels
    var_r = sum((p[0] - mean_r) ** 2 for p in pixels) / n
    var_g = sum((p[1] - mean_g) ** 2 for p in pixels) / n
    var_b = sum((p[2] - mean_b) ** 2 for p in pixels) / n
    std_avg = ((var_r ** 0.5) + (var_g ** 0.5) + (var_b ** 0.5)) / 3.0

    # Neutrality: difference between strongest and weakest mean RGB channel
    chroma = max(mean_r, mean_g, mean_b) - min(mean_r, mean_g, mean_b)

    return {
        "mean_luma": round(mean_luma, 1),
        "std_avg": round(std_avg, 1),
        "chroma": round(chroma, 1),
    }


def analyze_signature_ink(img: Image.Image) -> dict[str, float]:
    """Measure dark ink pixel ratio and contrast for scanned signatures."""
    gray = img.convert("L")
    gray.thumbnail((300, 150), Image.Resampling.LANCZOS)
    pixels = _iter_pixels(gray)
    n = max(1, len(pixels))
    dark_ratio = sum(1 for p in pixels if p < 160) / n
    mean_luma = sum(pixels) / n
    return {
        "dark_ratio": round(dark_ratio, 4),
        "mean_luma": round(mean_luma, 1),
    }


def _check_format_and_size(path: Path, actual_format: str, spec: DocSpec, checks: list[CheckItem]) -> None:
    allowed = {f.upper() for f in spec.formats}
    normalized_actual = actual_format.upper()
    fmt_ok = normalized_actual in allowed or (normalized_actual == "JPEG" and "JPG" in allowed)
    checks.append(
        CheckItem(
            rule="format",
            passed=fmt_ok,
            expected="/".join(spec.formats),
            actual=normalized_actual or "UNKNOWN",
            fixable=spec.doc_type in {"photo", "signature"} and "PDF" not in allowed,
            remediation="Convert image format locally to " + "/".join(spec.formats),
        )
    )

    kb = file_size_kb(path)
    if spec.min_kb is not None or spec.max_kb is not None:
        too_small = spec.min_kb is not None and kb < spec.min_kb
        too_large = spec.max_kb is not None and kb > spec.max_kb
        passed = not (too_small or too_large)
        if spec.min_kb is not None and spec.max_kb is not None:
            exp = f"{spec.min_kb:g}–{spec.max_kb:g} KB"
        elif spec.max_kb is not None:
            exp = f"<= {spec.max_kb:g} KB"
        else:
            exp = f">= {spec.min_kb:g} KB"

        fixable = spec.doc_type in {"photo", "signature"}
        remediation = (
            "Re-compress / adjust JPEG quality locally to hit the exact KB range."
            if fixable
            else "Re-scan PDF at lower DPI (150 DPI grayscale) to reduce file size safely."
        )
        checks.append(
            CheckItem(
                rule="file_size",
                passed=passed,
                expected=exp,
                actual=f"{kb:.1f} KB",
                fixable=fixable,
                remediation=remediation,
            )
        )


def validate_image_doc(doc_type: str, file_path: str, spec: DocSpec) -> DocumentAudit:
    """Validate a photo or signature image against its DocSpec."""
    path = Path(file_path)
    if not path.exists():
        return DocumentAudit(
            doc_type=doc_type,
            file_path=file_path,
            status="MISSING",
            checks=[
                CheckItem(
                    rule="exists",
                    passed=False,
                    expected="File present locally",
                    actual="Missing",
                    fixable=False,
                    remediation=f"Provide a valid {doc_type} file path.",
                )
            ],
        )

    checks: list[CheckItem] = []
    meta: dict[str, Any] = {"size_kb": round(file_size_kb(path), 1)}

    try:
        with Image.open(path) as raw_img:
            actual_format = (raw_img.format or path.suffix.lstrip(".")).upper()
            has_rotation = _has_exif_rotation(raw_img)
            img = ImageOps.exif_transpose(raw_img)
            img.load()
            w, h = img.size
            dpi_x, dpi_y = _read_dpi(raw_img)
            sharpness = compute_sharpness(img)
            bg = analyze_background(img) if doc_type == "photo" else {}
            ink = analyze_signature_ink(img) if doc_type == "signature" else {}
    except Exception as exc:
        return DocumentAudit(
            doc_type=doc_type,
            file_path=file_path,
            status="RETAKE_REQUIRED",
            checks=[
                CheckItem(
                    rule="readable_image",
                    passed=False,
                    expected="Valid, uncorrupted image file",
                    actual=f"Unreadable ({exc})",
                    fixable=False,
                    remediation="Upload a clear, uncorrupted JPG/PNG image.",
                )
            ],
            metadata=meta,
        )

    meta.update(
        {
            "format": actual_format,
            "width_px": w,
            "height_px": h,
            "dpi": [round(dpi_x), round(dpi_y)] if (dpi_x and dpi_y) else None,
            "sharpness": round(sharpness, 1),
            "exif_rotated": has_rotation,
            **(bg and {"background": bg}),
            **(ink and {"ink": ink}),
        }
    )

    _check_format_and_size(path, actual_format, spec, checks)

    if has_rotation:
        checks.append(
            CheckItem(
                rule="orientation",
                passed=False,
                expected="Upright (EXIF orientation = 1)",
                actual="Rotated EXIF flag detected",
                fixable=True,
                remediation="Apply EXIF auto-rotation cleanly without changing content.",
            )
        )

    # Dimensions & aspect ratio
    target_w, target_h = spec.target_pixels()
    target_aspect = spec.target_aspect()
    actual_aspect = w / h if h else 0.0

    if target_aspect:
        aspect_diff = abs(actual_aspect - target_aspect) / target_aspect
        checks.append(
            CheckItem(
                rule="aspect_ratio",
                passed=aspect_diff <= spec.aspect_tolerance,
                expected=f"{target_aspect:.2f}:1 (±{int(spec.aspect_tolerance * 100)}%)",
                actual=f"{actual_aspect:.2f}:1 ({w}x{h} px)",
                fixable=True,
                remediation="Center-crop or white-pad to match required aspect ratio.",
            )
        )

    if target_w and target_h:
        tol_w = max(8, int(target_w * 0.06))
        tol_h = max(8, int(target_h * 0.06))
        dims_ok = abs(w - target_w) <= tol_w and abs(h - target_h) <= tol_h
        checks.append(
            CheckItem(
                rule="dimensions",
                passed=dims_ok,
                expected=f"{target_w}x{target_h} px",
                actual=f"{w}x{h} px",
                fixable=True,
                remediation=f"Resize/crop locally to {target_w}x{target_h} px.",
            )
        )

    if spec.min_dpi:
        actual_dpi = min(dpi_x, dpi_y) if (dpi_x and dpi_y) else None
        dpi_ok = actual_dpi is not None and actual_dpi >= spec.min_dpi - 1
        checks.append(
            CheckItem(
                rule="dpi",
                passed=dpi_ok,
                expected=f">= {spec.min_dpi} DPI",
                actual=f"{actual_dpi:.0f} DPI" if actual_dpi else "Missing DPI tag",
                fixable=True,
                remediation=f"Embed {spec.min_dpi} DPI metadata tag when exporting.",
            )
        )

    # Photo-specific HONEST quality checks (NEVER silently faked!)
    if doc_type == "photo":
        is_sharp = sharpness >= BLUR_VARIANCE_THRESHOLD
        checks.append(
            CheckItem(
                rule="sharpness",
                passed=is_sharp,
                expected=f"Sharp photo (score >= {BLUR_VARIANCE_THRESHOLD:g})",
                actual=f"Score {sharpness:.1f} ({'clear' if is_sharp else 'blurry'})",
                fixable=False,
                remediation="Cannot safely auto-fix blur — retake in good light holding camera steady.",
            )
        )

        if spec.require_white_background:
            is_white = bg["mean_luma"] >= 225 and bg["chroma"] <= 18 and bg["std_avg"] <= 28
            checks.append(
                CheckItem(
                    rule="background_white",
                    passed=is_white,
                    expected="Plain white background (luma >= 225, low color cast/clutter)",
                    actual=f"luma={bg['mean_luma']}, color_cast={bg['chroma']}, clutter={bg['std_avg']}",
                    fixable=False,
                    remediation=(
                        "Will NOT artificially cut out your face — retake against a plain white wall "
                        "or brightly lit white sheet."
                    ),
                )
            )
        elif spec.require_light_background:
            is_light = bg["mean_luma"] >= 180 and bg["std_avg"] <= 42
            checks.append(
                CheckItem(
                    rule="background_light",
                    passed=is_light,
                    expected="Plain light background (luma >= 180, uniform)",
                    actual=f"luma={bg['mean_luma']}, clutter={bg['std_avg']}",
                    fixable=False,
                    remediation="Retake against a plain light-colored wall without shadows or objects.",
                )
            )

    # Signature-specific quality checks
    if doc_type == "signature":
        if spec.require_landscape:
            checks.append(
                CheckItem(
                    rule="orientation_landscape",
                    passed=w > h,
                    expected="Landscape (width > height)",
                    actual=f"{w}x{h} px",
                    fixable=False,
                    remediation="Re-scan or crop the signature horizontally on plain white paper.",
                )
            )
        has_ink = 0.008 <= ink["dark_ratio"] <= 0.55
        checks.append(
            CheckItem(
                rule="signature_clarity",
                passed=has_ink,
                expected="Visible dark ink on white paper (0.8%–55% ink pixels)",
                actual=f"{ink['dark_ratio'] * 100:.1f}% ink coverage",
                fixable=False,
                remediation="Sign clearly with black/blue pen on clean white paper and photograph evenly.",
            )
        )

    errors = [c for c in checks if not c.passed and c.severity == "error"]
    if not errors:
        status = "READY"
    elif any(not c.fixable for c in errors):
        status = "RETAKE_REQUIRED"
    else:
        status = "FIXABLE"

    return DocumentAudit(
        doc_type=doc_type,
        file_path=file_path,
        status=status,
        checks=checks,
        metadata=meta,
    )


def validate_pdf_doc(doc_type: str, file_path: str, spec: DocSpec) -> DocumentAudit:
    """Validate an ID/certificate PDF document against size, format, and page count."""
    path = Path(file_path)
    if not path.exists():
        return DocumentAudit(
            doc_type=doc_type,
            file_path=file_path,
            status="MISSING",
            checks=[
                CheckItem(
                    rule="exists",
                    passed=False,
                    expected="PDF file present locally",
                    actual="Missing",
                    fixable=False,
                    remediation="Provide a valid PDF document path.",
                )
            ],
        )

    checks: list[CheckItem] = []
    kb = file_size_kb(path)
    meta: dict[str, Any] = {"size_kb": round(kb, 1)}

    header = path.read_bytes()[:5]
    is_pdf = header == b"%PDF-"
    actual_fmt = "PDF" if is_pdf else path.suffix.lstrip(".").upper()
    meta["format"] = actual_fmt

    _check_format_and_size(path, actual_fmt, spec, checks)

    if is_pdf:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            pages = len(reader.pages)
            encrypted = reader.is_encrypted
            meta["pages"] = pages
            meta["encrypted"] = encrypted
            checks.append(
                CheckItem(
                    rule="pdf_unencrypted",
                    passed=not encrypted,
                    expected="Unencrypted PDF (no password)",
                    actual="Encrypted" if encrypted else "Readable",
                    fixable=False,
                    remediation="Remove password protection before uploading to application portal.",
                )
            )
            if spec.max_pages is not None:
                checks.append(
                    CheckItem(
                        rule="pdf_pages",
                        passed=pages <= spec.max_pages,
                        expected=f"<= {spec.max_pages} pages",
                        actual=f"{pages} pages",
                        fixable=False,
                        remediation=f"Keep only the required front/back pages (max {spec.max_pages}).",
                    )
                )
        except ImportError:
            meta["pages"] = None
        except Exception as exc:
            checks.append(
                CheckItem(
                    rule="pdf_integrity",
                    passed=False,
                    expected="Valid PDF structure",
                    actual=f"Corrupt/unreadable ({exc})",
                    fixable=False,
                    remediation="Re-export the ID document as a clean PDF.",
                )
            )

    errors = [c for c in checks if not c.passed and c.severity == "error"]
    status = "READY" if not errors else "RETAKE_REQUIRED"
    return DocumentAudit(
        doc_type=doc_type,
        file_path=file_path,
        status=status,
        checks=checks,
        metadata=meta,
    )


def audit_form(form_id: str, notice: NoticeSpec, docs: dict[str, str]) -> AuditReport:
    """Run readiness audit across all document rules declared in a NoticeSpec."""
    doc_audits: dict[str, DocumentAudit] = {}

    for doc_type, spec in notice.docs.items():
        file_path = docs.get(doc_type, "")
        if not file_path:
            doc_audits[doc_type] = DocumentAudit(
                doc_type=doc_type,
                file_path="",
                status="MISSING",
                checks=[
                    CheckItem(
                        rule="exists",
                        passed=False,
                        expected=f"{doc_type} attached to vault",
                        actual="Not enrolled",
                        fixable=False,
                        remediation=f"Attach a {doc_type} using `formready watch-add`.",
                    )
                ],
            )
            continue

        if doc_type == "id_doc" or ("PDF" in {f.upper() for f in spec.formats} and len(spec.formats) == 1):
            doc_audits[doc_type] = validate_pdf_doc(doc_type, file_path, spec)
        else:
            doc_audits[doc_type] = validate_image_doc(doc_type, file_path, spec)

    overall = (
        "READY"
        if doc_audits and all(d.status == "READY" for d in doc_audits.values())
        else "NOT_READY"
    )
    return AuditReport(
        form_id=form_id,
        notice_title=notice.title,
        version_label=notice.version_label,
        deadline=notice.deadline,
        overall_status=overall,
        checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        documents=doc_audits,
    )
