from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ReportProfile = Literal["delivery", "engineering", "qa", "executive", "audit"]
ReportFormat = Literal["md", "json"]
FindingSeverity = Literal["info", "warn", "block"]
ReportStatus = Literal["empty", "pass", "warn", "block"]


@dataclass(frozen=True)
class ReportFinding:
    source: Literal["governance", "lifecycle", "traceability"]
    rule: str
    severity: FindingSeverity
    message: str
    record_id: str | None = None
    owner: str | None = None


@dataclass(frozen=True)
class ReportInput:
    governance: dict[str, Any] | None = None
    lifecycle: dict[str, Any] | None = None
    traceability: dict[str, Any] | None = None
    profile: ReportProfile = "delivery"
    include_audit: bool = False
    context: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name, value in (
            ("governance", self.governance),
            ("lifecycle", self.lifecycle),
            ("traceability", self.traceability),
        ):
            if value is not None and not isinstance(value, dict):
                raise TypeError(f"{name} must be a dict")
