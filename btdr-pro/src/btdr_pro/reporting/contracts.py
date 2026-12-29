from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _ensure_optional_dict(value: Any, field_name: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError(f"{field_name} must be a dict or None, got {type(value).__name__}")
    return value


@dataclass(frozen=True)
class ReportInput:
    """Normalized optional inputs aggregated by the reporting module."""

    governance: dict[str, Any] | None = None
    lifecycle: dict[str, Any] | None = None
    traceability: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "governance", _ensure_optional_dict(self.governance, "governance")
        )
        object.__setattr__(
            self, "lifecycle", _ensure_optional_dict(self.lifecycle, "lifecycle")
        )
        object.__setattr__(
            self, "traceability", _ensure_optional_dict(self.traceability, "traceability")
        )

    @property
    def sources_present(self) -> list[str]:
        present: list[str] = []
        if self.governance is not None:
            present.append("governance")
        if self.lifecycle is not None:
            present.append("lifecycle")
        if self.traceability is not None:
            present.append("traceability")
        return present

    @property
    def sources_missing(self) -> list[str]:
        present = set(self.sources_present)
        return [name for name in ("governance", "lifecycle", "traceability") if name not in present]


@dataclass(frozen=True)
class ReportSummary:
    """Aggregated executive and PM report payload."""

    status: str
    exit_code: int
    sources_present: list[str] = field(default_factory=list)
    sources_missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    top_findings: list[dict[str, Any]] = field(default_factory=list)
    markdown: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "exit_code": self.exit_code,
            "sources_present": list(self.sources_present),
            "sources_missing": list(self.sources_missing),
            "warnings": list(self.warnings),
            "counts": dict(self.counts),
            "top_findings": list(self.top_findings),
            "markdown": self.markdown,
        }
