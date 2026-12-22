"""Core data models for FormReady."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DocSpec:
    """Validation rules for a single document slot (photo, signature, id_doc)."""

    doc_type: str  # "photo" | "signature" | "id_doc"
    formats: list[str] = field(default_factory=lambda: ["JPG", "JPEG"])
    min_kb: float | None = None
    max_kb: float | None = None
    width_px: int | None = None
    height_px: int | None = None
    width_cm: float | None = None
    height_cm: float | None = None
    width_in: float | None = None
    height_in: float | None = None
    min_dpi: int | None = None
    aspect_ratio: float | None = None
    aspect_tolerance: float = 0.08
    require_light_background: bool = False
    require_white_background: bool = False
    require_landscape: bool = False
    max_pages: int | None = None

    def target_pixels(self) -> tuple[int | None, int | None]:
        """Compute canonical target pixel dimensions from px, cm, or inches."""
        if self.width_px and self.height_px:
            return self.width_px, self.height_px
        dpi = self.min_dpi or 200
        if self.width_cm and self.height_cm:
            return round((self.width_cm / 2.54) * dpi), round((self.height_cm / 2.54) * dpi)
        if self.width_in and self.height_in:
            return round(self.width_in * dpi), round(self.height_in * dpi)
        return None, None

    def target_aspect(self) -> float | None:
        if self.aspect_ratio:
            return self.aspect_ratio
        w, h = self.target_pixels()
        if w and h:
            return w / h
        if self.width_cm and self.height_cm:
            return self.width_cm / self.height_cm
        if self.width_in and self.height_in:
            return self.width_in / self.height_in
        return None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DocSpec:
        return cls(**data)


@dataclass
class NoticeSpec:
    """Parsed requirement specification extracted from an official notice."""

    title: str = "Untitled Form Notice"
    version_label: str | None = None
    deadline: str | None = None
    source_sha256: str = ""
    confidence: str = "high"  # "high" | "medium" | "low"
    notes: list[str] = field(default_factory=list)
    docs: dict[str, DocSpec] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "version_label": self.version_label,
            "deadline": self.deadline,
            "source_sha256": self.source_sha256,
            "confidence": self.confidence,
            "notes": list(self.notes),
            "docs": {k: v.to_dict() for k, v in self.docs.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NoticeSpec:
        docs = {k: DocSpec.from_dict(v) for k, v in data.get("docs", {}).items()}
        return cls(
            title=data.get("title", "Untitled Form Notice"),
            version_label=data.get("version_label"),
            deadline=data.get("deadline"),
            source_sha256=data.get("source_sha256", ""),
            confidence=data.get("confidence", "high"),
            notes=list(data.get("notes", [])),
            docs=docs,
        )


@dataclass
class CheckItem:
    """A single validation assertion for a document."""

    rule: str
    passed: bool
    expected: str
    actual: str
    fixable: bool = False
    severity: str = "error"  # "error" | "warning"
    remediation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DocumentAudit:
    """Audit result for one enrolled document."""

    doc_type: str
    file_path: str
    status: str  # "READY" | "FIXABLE" | "RETAKE_REQUIRED" | "MISSING"
    checks: list[CheckItem] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def failed_checks(self) -> list[CheckItem]:
        return [c for c in self.checks if not c.passed and c.severity == "error"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc_type": self.doc_type,
            "file_path": self.file_path,
            "status": self.status,
            "metadata": self.metadata,
            "checks": [c.to_dict() for c in self.checks],
        }


@dataclass
class AuditReport:
    """Full readiness audit across all documents for a single form."""

    form_id: str
    notice_title: str
    version_label: str | None
    deadline: str | None
    overall_status: str  # "READY" | "NOT_READY"
    checked_at: str
    documents: dict[str, DocumentAudit] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "form_id": self.form_id,
            "notice_title": self.notice_title,
            "version_label": self.version_label,
            "deadline": self.deadline,
            "overall_status": self.overall_status,
            "checked_at": self.checked_at,
            "documents": {k: v.to_dict() for k, v in self.documents.items()},
        }


@dataclass
class FixResult:
    """Result of attempting a local auto-fix for a document."""

    doc_type: str
    source_path: str
    staged_path: str | None
    actions_taken: list[str] = field(default_factory=list)
    blocked_reasons: list[str] = field(default_factory=list)
    before_status: str = ""
    after_status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RuleChange:
    """A single semantic rule change between two versions of a notice."""

    scope: str  # e.g. "deadline", "version_label", "photo.max_kb"
    old_value: Any
    new_value: Any
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
