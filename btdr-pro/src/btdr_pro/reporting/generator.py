from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from btdr_pro.reporting.contracts import ReportFinding, ReportInput, ReportProfile, ReportStatus


@dataclass(frozen=True)
class ReportSummary:
    status: ReportStatus
    exit_code: int
    counts: dict[str, int]
    warnings: list[str]
    sources_present: list[str]
    sources_missing: list[str]
    markdown: str
    profile: ReportProfile = "delivery"
    findings: list[ReportFinding] = field(default_factory=list)
    next_actions: list[dict[str, str | None]] = field(default_factory=list)


def _section_order(profile: ReportProfile, include_audit: bool) -> list[str]:
    base: dict[ReportProfile, list[str]] = {
        "delivery": ["blind_spots", "lineage_gaps", "blockers", "next_actions"],
        "engineering": ["decision_debt", "lineage_gaps", "blockers", "next_actions"],
        "qa": ["tdr_coverage", "blockers", "blind_spots", "next_actions"],
        "executive": ["readiness", "blind_spots", "blockers", "next_actions"],
        "audit": ["attestation", "blockers", "lineage_gaps", "blind_spots"],
    }
    sections = list(base[profile])
    if include_audit and "attestation" not in sections:
        sections.append("attestation")
    return sections


def build_report(report_input: ReportInput) -> ReportSummary:
    present = [
        name
        for name, payload in (
            ("governance", report_input.governance),
            ("lifecycle", report_input.lifecycle),
            ("traceability", report_input.traceability),
        )
        if payload is not None
    ]
    missing = [
        name
        for name in ("governance", "lifecycle", "traceability")
        if name not in present
    ]

    gov = report_input.governance or {}
    findings_raw = gov.get("findings", [])
    if not isinstance(findings_raw, list):
        raise TypeError("governance.findings must be a list")

    findings: list[ReportFinding] = []
    block_count = 0
    warn_count = 0
    for item in findings_raw:
        severity: Any = item.get("severity", "warn")
        if severity == "block":
            block_count += 1
        elif severity == "warn":
            warn_count += 1
        findings.append(
            ReportFinding(
                source="governance",
                rule=str(item.get("rule", "policy")),
                severity=severity if severity in ("info", "warn", "block") else "warn",
                message=str(item.get("message", "")),
                record_id=item.get("record_id"),
                owner=item.get("owner"),
            )
        )

    warnings = [f"Missing source: {src}" for src in missing]
    if not present:
        status: ReportStatus = "empty"
        exit_code = 0
    elif block_count > 0:
        status = "block"
        exit_code = 1
    elif warn_count > 0 or warnings:
        status = "warn"
        exit_code = 0
    else:
        status = "pass"
        exit_code = 0

    next_actions = [
        {
            "record_id": f.record_id,
            "owner": f.owner,
            "action": f"{f.rule}: {f.message}".strip(": "),
        }
        for f in findings
        if f.severity in ("block", "warn")
    ]

    sections = _section_order(report_input.profile, report_input.include_audit)
    lines = [
        "# BtDR Executive & Delivery Report",
        f"- Profile: `{report_input.profile}`",
        f"- Status: `{status}`",
        f"- Sections: `{', '.join(sections)}`",
    ]
    for f in findings:
        lines.append(f"- [{f.severity}] {f.record_id or 'N/A'}: {f.message}")

    return ReportSummary(
        status=status,
        exit_code=exit_code,
        counts={"governance_block": block_count, "governance_warn": warn_count},
        warnings=warnings,
        sources_present=sorted(present),
        sources_missing=missing,
        markdown="\n".join(lines),
        profile=report_input.profile,
        findings=findings,
        next_actions=next_actions,
    )
