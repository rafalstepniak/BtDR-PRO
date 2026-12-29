from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from btdr_pro.reporting.contracts import (
    FindingSeverity,
    ReportFinding,
    ReportInput,
    ReportProfile,
    ReportStatus,
)

_SECTION_TITLES: dict[str, str] = {
    "readiness": "Readiness & Gate Summary",
    "blind_spots": "Blind Spots & Missing Sources",
    "lineage_gaps": "Decision Lineage & Gaps",
    "decision_debt": "Decision Debt & Staleness",
    "tdr_coverage": "TDR Verification & Coverage",
    "blockers": "Blockers & Findings",
    "next_actions": "Next Actions",
    "attestation": "Attestation & Audit Trail",
}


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


def _normalize_severity(raw: Any, default: FindingSeverity = "warn") -> FindingSeverity:
    if raw in ("info", "warn", "block"):
        return raw
    return default


def _collect_governance_findings(gov: dict[str, Any]) -> tuple[list[ReportFinding], int, int]:
    findings_raw = gov.get("findings", [])
    if not isinstance(findings_raw, list):
        raise TypeError("governance.findings must be a list")

    findings: list[ReportFinding] = []
    block_count = 0
    warn_count = 0
    for item in findings_raw:
        if not isinstance(item, dict):
            raise TypeError("governance.findings items must be dicts")
        severity = _normalize_severity(item.get("severity"), default="warn")
        if severity == "block":
            block_count += 1
        elif severity == "warn":
            warn_count += 1
        record_id = item.get("record_id")
        owner = item.get("owner")
        findings.append(
            ReportFinding(
                source="governance",
                rule=str(item.get("rule", "policy")),
                severity=severity,
                message=str(item.get("message", "")),
                record_id=str(record_id) if record_id is not None else None,
                owner=str(owner) if owner is not None else None,
            )
        )
    return findings, block_count, warn_count


def _collect_lifecycle_findings(lifecycle: dict[str, Any]) -> tuple[list[ReportFinding], int]:
    stale_records = lifecycle.get("stale_records", [])
    if stale_records is None:
        return [], 0
    if not isinstance(stale_records, list):
        raise TypeError("lifecycle.stale_records must be a list")

    findings: list[ReportFinding] = []
    for item in stale_records:
        if not isinstance(item, dict):
            continue
        record_id = item.get("record_id")
        age_days = item.get("age_days")
        msg = f"Stale decision ({age_days}d)" if age_days is not None else "Stale decision"
        findings.append(
            ReportFinding(
                source="lifecycle",
                rule="stale_decision",
                severity="warn",
                message=msg,
                record_id=str(record_id) if record_id is not None else None,
                owner=str(item["owner"]) if item.get("owner") is not None else None,
            )
        )
    return findings, len(findings)


def _collect_traceability_findings(traceability: dict[str, Any]) -> tuple[list[ReportFinding], int]:
    gaps = traceability.get("gaps", [])
    if gaps is None:
        return [], 0
    if not isinstance(gaps, list):
        raise TypeError("traceability.gaps must be a list")

    findings: list[ReportFinding] = []
    for item in gaps:
        if not isinstance(item, dict):
            continue
        severity = _normalize_severity(item.get("severity"), default="warn")
        record_id = item.get("record_id") or item.get("id")
        rule = str(item.get("rule", "coverage_gap"))
        message = str(item.get("message", rule))
        findings.append(
            ReportFinding(
                source="traceability",
                rule=rule,
                severity=severity,
                message=message,
                record_id=str(record_id) if record_id is not None else None,
                owner=str(item["owner"]) if item.get("owner") is not None else None,
            )
        )
    return findings, len(findings)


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

    findings: list[ReportFinding] = []
    gov_block = 0
    gov_warn = 0
    lifecycle_warn = 0
    traceability_gaps = 0

    if report_input.governance is not None:
        gov_findings, gov_block, gov_warn = _collect_governance_findings(report_input.governance)
        findings.extend(gov_findings)

    if report_input.lifecycle is not None:
        lc_findings, lifecycle_warn = _collect_lifecycle_findings(report_input.lifecycle)
        findings.extend(lc_findings)

    if report_input.traceability is not None:
        tr_findings, traceability_gaps = _collect_traceability_findings(report_input.traceability)
        findings.extend(tr_findings)

    warnings = [f"Missing source: {src}" for src in missing]
    block_total = sum(1 for f in findings if f.severity == "block")
    warn_total = sum(1 for f in findings if f.severity == "warn")

    if not present:
        status: ReportStatus = "empty"
        exit_code = 0
    elif block_total > 0:
        status = "block"
        exit_code = 1
    elif warn_total > 0 or warnings:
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
        f"- Sources present: `{', '.join(sorted(present)) or 'none'}`",
        f"- Sources missing: `{', '.join(missing) or 'none'}`",
    ]

    for section in sections:
        title = _SECTION_TITLES.get(section, section)
        lines.append(f"## {title}")
        if section == "blind_spots":
            if missing:
                for src in missing:
                    lines.append(f"- Missing source: `{src}`")
            else:
                lines.append("- No missing sources.")
        elif section == "next_actions":
            if next_actions:
                for action in next_actions:
                    owner = action["owner"] or "unassigned"
                    rid = action["record_id"] or "N/A"
                    lines.append(f"- `{rid}` ({owner}): {action['action']}")
            else:
                lines.append("- No pending actions.")
        elif section == "attestation":
            ctx = report_input.context or {}
            lines.append(f"- Initiative: `{ctx.get('initiative', 'N/A')}`")
            lines.append(f"- Manifest version: `{ctx.get('manifest_version', 'N/A')}`")
            lines.append(f"- Bundle: `{ctx.get('bundle_name', 'N/A')}`")
        else:
            matching = [
                f
                for f in findings
                if (section == "decision_debt" and f.source == "lifecycle")
                or (section == "tdr_coverage" and f.source == "traceability")
                or (section == "blockers" and f.severity == "block")
                or (section in ("readiness", "lineage_gaps") and f.severity in ("block", "warn"))
            ]
            if matching:
                for f in matching:
                    lines.append(f"- [{f.severity}] {f.record_id or 'N/A'}: {f.message}")
            else:
                lines.append("- No items.")

    return ReportSummary(
        status=status,
        exit_code=exit_code,
        counts={
            "governance_block": gov_block,
            "governance_warn": gov_warn,
            "lifecycle_warn": lifecycle_warn,
            "traceability_gaps": traceability_gaps,
        },
        warnings=warnings,
        sources_present=sorted(present),
        sources_missing=missing,
        markdown="\n".join(lines),
        profile=report_input.profile,
        findings=findings,
        next_actions=next_actions,
    )

def test_build_report_aggregates_all_sources_and_renders_attestation_heading() -> None:
    summary = build_report(
        ReportInput(
            governance={
                "findings": [
                    {
                        "record_id": "ADR-0001",
                        "rule": "required_field:owners",
                        "severity": "warn",
                        "owner": "arch",
                        "message": "Missing owners",
                    }
                ]
            },
            lifecycle={"stale_records": [{"record_id": "ADR-0002", "age_days": 400, "owner": "lead"}]},
            traceability={
                "gaps": [{"record_id": "TDR-0003", "rule": "missing_adr", "severity": "warn", "message": "No ADR"}]
            },
            profile="qa",
            include_audit=True,
            context={"initiative": "core-v1", "manifest_version": "0.1.0-alpha"},
        )
    )

    assert summary.status == "warn"
    assert summary.exit_code == 0
    assert summary.sources_missing == []
    assert summary.counts["governance_warn"] == 1
    assert summary.counts["lifecycle_warn"] == 1
    assert summary.counts["traceability_gaps"] == 1
    assert "## Attestation & Audit Trail" in summary.markdown
    assert "## TDR Verification & Coverage" in summary.markdown
    assert len(summary.next_actions) == 3
