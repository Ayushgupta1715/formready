"""Notice parser and global built-in presets for FormReady.

Supports:
- Plain text (.txt), Markdown (.md), HTML (.html/.htm)
- PDF (.pdf) via optional `pypdf`
- Remote HTTP(S) notice URLs (via stdlib `urllib.request`)
- Built-in presets for popular global & exam standards (SSC, UPSC, US Passport, Schengen Visa)
"""

from __future__ import annotations

import hashlib
import html
import re
import urllib.request
from pathlib import Path

from .models import DocSpec, NoticeSpec

PRESETS: dict[str, NoticeSpec] = {
    "ssc-exam": NoticeSpec(
        title="SSC Combined Exam (Standard Preset)",
        version_label="Preset v1",
        confidence="high",
        notes=["Standard 3.5x4.5 cm passport photo, landscape signature, and ID PDF."],
        docs={
            "photo": DocSpec(
                doc_type="photo",
                formats=["JPG", "JPEG"],
                min_kb=20,
                max_kb=50,
                width_cm=3.5,
                height_cm=4.5,
                min_dpi=200,
                require_light_background=True,
                require_white_background=False,
            ),
            "signature": DocSpec(
                doc_type="signature",
                formats=["JPG", "JPEG"],
                min_kb=10,
                max_kb=20,
                width_cm=4.0,
                height_cm=2.0,
                min_dpi=200,
                require_landscape=True,
            ),
            "id_doc": DocSpec(
                doc_type="id_doc",
                formats=["PDF"],
                max_kb=500,
                max_pages=2,
            ),
        },
    ),
    "upsc-exam": NoticeSpec(
        title="UPSC Exam (Standard Preset)",
        version_label="Preset v1",
        confidence="high",
        notes=["Square/350x350-550x550 compatible portrait photo with white background."],
        docs={
            "photo": DocSpec(
                doc_type="photo",
                formats=["JPG", "JPEG"],
                min_kb=20,
                max_kb=300,
                width_px=500,
                height_px=500,
                min_dpi=200,
                require_white_background=True,
            ),
            "signature": DocSpec(
                doc_type="signature",
                formats=["JPG", "JPEG"],
                min_kb=20,
                max_kb=300,
                width_px=500,
                height_px=350,
                min_dpi=200,
                require_landscape=True,
            ),
            "id_doc": DocSpec(
                doc_type="id_doc",
                formats=["PDF"],
                min_kb=20,
                max_kb=300,
                max_pages=2,
            ),
        },
    ),
    "us-passport": NoticeSpec(
        title="US Passport / Visa Photo (2x2 in)",
        version_label="Dept. of State Standard",
        confidence="high",
        notes=["Square 2x2 inch (600x600 px at 300 DPI), plain white/off-white background."],
        docs={
            "photo": DocSpec(
                doc_type="photo",
                formats=["JPG", "JPEG"],
                min_kb=50,
                max_kb=240,
                width_in=2.0,
                height_in=2.0,
                min_dpi=300,
                require_white_background=True,
            ),
        },
    ),
    "schengen-visa": NoticeSpec(
        title="Schengen Visa Photo (35x45 mm)",
        version_label="EU ICAO Standard",
        confidence="high",
        notes=["3.5x4.5 cm at 300 DPI, plain light/white background, JPEG format."],
        docs={
            "photo": DocSpec(
                doc_type="photo",
                formats=["JPG", "JPEG"],
                min_kb=30,
                max_kb=200,
                width_cm=3.5,
                height_cm=4.5,
                min_dpi=300,
                require_light_background=True,
            ),
        },
    ),
}


def get_preset(name: str) -> NoticeSpec:
    """Return a deep copy of a built-in preset."""
    key = name.strip().lower()
    if key not in PRESETS:
        available = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown preset '{name}'. Available presets: {available}")
    return NoticeSpec.from_dict(PRESETS[key].to_dict())


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _strip_html(raw: str) -> str:
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
    cleaned = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</tr>|</h[1-6]>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"[ \t]+", " ", cleaned)


def read_notice_source(source: str, timeout: int = 12) -> tuple[str, str]:
    """Read notice text and compute SHA-256 from a local file path or HTTP(S) URL.

    Returns:
        (normalized_text, sha256_hex)
    """
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(
            source,
            headers={"User-Agent": "FormReady/1.0 (+local-notice-watcher)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
            content_type = (resp.headers.get("Content-Type") or "").lower()
        if "pdf" in content_type or source.lower().split("?")[0].endswith(".pdf"):
            text = _extract_pdf_bytes(raw_bytes)
        else:
            decoded = raw_bytes.decode("utf-8", errors="replace")
            text = _strip_html(decoded) if ("html" in content_type or "<html" in decoded.lower()) else decoded
        return text.strip(), hashlib.sha256(raw_bytes).hexdigest()

    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"Notice file not found: {source}")

    raw_bytes = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = _extract_pdf_bytes(raw_bytes)
    elif suffix in {".html", ".htm"}:
        text = _strip_html(raw_bytes.decode("utf-8", errors="replace"))
    else:
        text = raw_bytes.decode("utf-8", errors="replace")
    return text.strip(), hashlib.sha256(raw_bytes).hexdigest()


def _extract_pdf_bytes(raw_bytes: bytes) -> str:
    try:
        from io import BytesIO
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "PDF notice parsing requires `pypdf`. Install with `pip install pypdf` "
            "or convert the notice to .txt/.md."
        ) from exc
    reader = PdfReader(BytesIO(raw_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def _split_sections(text: str) -> dict[str, str]:
    """Bucket notice lines into photo / signature / id_doc / general sections."""
    sections: dict[str, list[str]] = {
        "general": [],
        "photo": [],
        "signature": [],
        "id_doc": [],
    }
    current = "general"

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()

        is_heading = (
            line.startswith("#")
            or line.endswith(":")
            or (len(line) <= 65 and not re.search(r"\d+\s*(kb|mb|px|cm|mm|dpi)", low))
        )
        if is_heading:
            if any(k in low for k in ("photograph", "passport photo", "candidate photo", "photo requirement", "photo spec", "photo:")):
                current = "photo"
            elif any(k in low for k in ("signature", "sign requirement", "sign:")):
                current = "signature"
            elif any(k in low for k in ("id proof", "identity", "document", "certificate", "passport copy", "id doc", "pdf upload")):
                current = "id_doc"
            elif any(k in low for k in ("deadline", "important date", "last date", "corrigendum", "overview", "notice", "general")):
                current = "general"
        sections[current].append(line)

    return {k: "\n".join(v) for k, v in sections.items()}


def _parse_size_kb(text: str) -> tuple[float | None, float | None]:
    low = text.lower()
    # Range: e.g. "20 KB to 50 KB", "20-50KB", "between 50 and 100 kb"
    m = re.search(
        r"(?:between\s+)?(\d+(?:\.\d+)?)\s*(kb|mb)?\s*(?:-|–|to|and)\s*(\d+(?:\.\d+)?)\s*(kb|mb)\b",
        low,
    )
    if m:
        lo_val = float(m.group(1))
        lo_unit = m.group(2) or m.group(4)
        hi_val = float(m.group(3))
        hi_unit = m.group(4)
        lo_kb = lo_val * 1024 if lo_unit == "mb" else lo_val
        hi_kb = hi_val * 1024 if hi_unit == "mb" else hi_val
        return lo_kb, hi_kb

    min_kb: float | None = None
    max_kb: float | None = None
    m_max = re.search(
        r"(?:max(?:imum)?|up\s*to|not\s+exceed(?:ing)?|<=?|below|under)\s*(\d+(?:\.\d+)?)\s*(kb|mb)\b",
        low,
    )
    if m_max:
        val = float(m_max.group(1))
        max_kb = val * 1024 if m_max.group(2) == "mb" else val

    m_min = re.search(r"(?:min(?:imum)?|at\s*least|>=?)\s*(\d+(?:\.\d+)?)\s*(kb|mb)\b", low)
    if m_min:
        val = float(m_min.group(1))
        min_kb = val * 1024 if m_min.group(2) == "mb" else val

    return min_kb, max_kb


def _parse_formats(text: str, default: list[str]) -> list[str]:
    low = text.lower()
    found: list[str] = []
    if re.search(r"\b(?:jpe?g)\b", low):
        found.extend(["JPG", "JPEG"])
    if re.search(r"\bpng\b", low):
        found.append("PNG")
    if re.search(r"\bpdf\b", low):
        found.append("PDF")
    if found:
        # Preserve order, deduplicate
        return list(dict.fromkeys(found))
    return list(default)


def _parse_doc_spec(doc_type: str, block: str) -> DocSpec:
    default_formats = ["PDF"] if doc_type == "id_doc" else ["JPG", "JPEG"]
    spec = DocSpec(doc_type=doc_type, formats=_parse_formats(block, default_formats))

    low = block.lower()
    min_kb, max_kb = _parse_size_kb(block)
    spec.min_kb = min_kb
    spec.max_kb = max_kb

    # Pixel dimensions e.g. 600x600 px
    m_px = re.search(r"(\d{2,4})\s*[x×]\s*(\d{2,4})\s*(?:px|pixels?)\b", low)
    if m_px:
        spec.width_px = int(m_px.group(1))
        spec.height_px = int(m_px.group(2))

    # Centimeter / millimeter dimensions e.g. 3.5 x 4.5 cm or 35 x 45 mm
    m_cm = re.search(r"(\d+(?:\.\d+)?)\s*(?:cm)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*cm\b", low)
    if m_cm:
        spec.width_cm = float(m_cm.group(1))
        spec.height_cm = float(m_cm.group(2))
    else:
        m_mm = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm\b", low)
        if m_mm:
            spec.width_cm = round(float(m_mm.group(1)) / 10.0, 2)
            spec.height_cm = round(float(m_mm.group(2)) / 10.0, 2)

    # Inch dimensions e.g. 2 x 2 in / inches
    m_in = re.search(r"(\d+(?:\.\d+)?)\s*(?:in|inch|inches)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(?:in|inch|inches)\b", low)
    if m_in:
        spec.width_in = float(m_in.group(1))
        spec.height_in = float(m_in.group(2))

    # DPI
    m_dpi = re.search(r"(\d{2,4})\s*dpi\b", low)
    if m_dpi:
        spec.min_dpi = int(m_dpi.group(1))

    # Background rules for photos
    if doc_type == "photo":
        if re.search(r"white\s+background\s+(?:only|mandatory|required)|plain\s+white\s+background|pure\s+white\s+background|background\s*[:\-]\s*(?:plain\s+)?white", low):
            spec.require_white_background = True
            spec.require_light_background = True
        elif re.search(r"light(?:\s+colou?red?)?\s+background|plain\s+light", low):
            spec.require_light_background = True

    if doc_type == "signature":
        if "landscape" in low or "horizontal" in low or (spec.target_aspect() and spec.target_aspect() > 1.0):
            spec.require_landscape = True

    if doc_type == "id_doc":
        m_pages = re.search(r"(?:max(?:imum)?|up\s*to)\s*(\d+)\s*pages?\b", low)
        if m_pages:
            spec.max_pages = int(m_pages.group(1))

    return spec


def parse_notice_text(text: str, source_sha256: str = "") -> NoticeSpec:
    """Parse structured NoticeSpec from notice text."""
    lines = [ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0][:100] if lines else "Untitled Form Notice"

    version_label: str | None = None
    m_ver = re.search(
        r"(corrigendum\s*(?:#|no\.?)?\s*\d+|amendment\s*(?:#|no\.?)?\s*\d+|version\s*[:\-]?\s*[\w.\-]+|notice\s*v\d+(?:\.\d+)?)",
        text,
        flags=re.I,
    )
    if m_ver:
        version_label = m_ver.group(1).strip()

    deadline: str | None = None
    m_dl = re.search(
        r"(?:last\s+date|deadline|closing\s+date|apply\s+by|submission\s+deadline)\s*[:\-]?\s*([^\n.;]+)",
        text,
        flags=re.I,
    )
    if m_dl:
        deadline = m_dl.group(1).strip()

    sections = _split_sections(text)
    docs: dict[str, DocSpec] = {}
    extracted_rule_count = 0

    for doc_type in ("photo", "signature", "id_doc"):
        block = sections[doc_type]
        if not block:
            continue
        spec = _parse_doc_spec(doc_type, block)
        docs[doc_type] = spec
        if any(
            [
                spec.min_kb is not None,
                spec.max_kb is not None,
                spec.width_px is not None,
                spec.width_cm is not None,
                spec.width_in is not None,
                spec.min_dpi is not None,
                spec.require_white_background,
            ]
        ):
            extracted_rule_count += 1

    notes: list[str] = []
    if not docs:
        confidence = "low"
        notes.append(
            "Could not detect clear document sections. Ask user to confirm rules or select a preset."
        )
    elif extracted_rule_count < len(docs):
        confidence = "medium"
        notes.append("Some document sections had partial rules; please confirm before submission.")
    else:
        confidence = "high"

    # Surface corrigendum / special warnings
    for ln in text.splitlines():
        if re.search(r"\b(mandatory|revised|changed|updated|corrigendum|strictly|rejected|no\s+selfie)\b", ln, flags=re.I):
            cleaned = ln.strip().lstrip("-*• ").strip()
            if cleaned and cleaned not in notes and len(notes) < 6:
                notes.append(cleaned[:140])

    return NoticeSpec(
        title=title,
        version_label=version_label,
        deadline=deadline,
        source_sha256=source_sha256 or sha256_text(text),
        confidence=confidence,
        notes=notes,
        docs=docs,
    )


def parse_notice(source: str) -> NoticeSpec:
    """Load and parse a notice from a local path or URL."""
    text, digest = read_notice_source(source)
    return parse_notice_text(text, source_sha256=digest)
