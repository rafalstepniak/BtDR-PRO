from __future__ import annotations

from typing import Any

from btdr_pro.reporting.contracts import ReportInput, ReportSummary

_ALLOWED_SEVERITIES = {"block", "warn", "pass"}


def _extract_governance_stats(gov: dict[str, Any]) -> tuple[int, int, list[dict[str, Any]], str]:
    raw_findings = gov.get("findings", [])
    if not isinstance(raw_findings, list):
        raise TypeError("governance.findings must be a list")

    block_count = 0
    warn_count = 0
    normalized: list[dict[str, Any]] = []

    for item in raw_findings:
        if not isinstance(item, dict):
            raise TypeError("governance.findings items must be dicts")
        severity = str(item.get("severity", "warn")).lower()
        if severity == "block":
            block_count += 1
        elif severity == "warn":
            warn_count += 1
        normalized.append(
            {
                "record_id": str(item.get("record_id", "")),
                "rule": str(item.get("rule", "")),
                "severity": severity,
                "message": str(item.get("message", "")),
            }
        )

    gov_status = str(gov.get("status", "pass")).lower()
    if gov_status not in _ALLOWED_SEVERITIES:
        gov_status = "block" if block_count > 0 else ("warn" if warn_count > 0 else "pass")
    return block_count, warn_count, normalized, gov_status


def _extract_int_field(source: dict[str, Any], key: str, prefix: str) -> int:
    value = source.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{prefix}.{key} must be an int")
    if value < 0:
        raise ValueError(f"{prefix}.{key} must be non-negative")
    return value


def build_report(
    report_input: ReportInput,
    *,
    max_top_findings: int = 10,
    fail_on_warn: bool = False,
) -> ReportSummary:
    if max_top_findings < 0:
        raise ValueError("max_top_findings must be non-negative")

    present = report_input.sources_present
    missing = report_input.sources_missing
    warnings: list[str] = [f"Missing optional source: {name}" for name in missing]

    gov_block = 0
    gov_warn = 0
    gov_status = "pass"
    top_findings: list[dict[str, Any]] = []

    if report_input.governance is not None:
        gov_block, gov_warn, findings, gov_status = _extract_governance_stats(
            report_input.governance
        )
        top_findings = findings[:max_top_findings]

    stale_count = 0
    superseded_count = 0
    if report_input.lifecycle is not None:
        stale_count = _extract_int_field(report_input.lifecycle, "stale_count", "lifecycle")
        superseded_count = _extract_int_field(
            report_input.lifecycle, "superseded_count", "lifecycle"
        )

    gaps_count = 0
    coverage_pct = 0
    if report_input.traceability is not None:
        gaps_count = _extract_int_field(report_input.traceability, "gaps_count", "traceability")
        coverage_pct = _extract_int_field(
            report_input.traceability, "coverage_pct", "traceability"
        )

    counts = {
        "governance_block": gov_block,
        "governance_warn": gov_warn,
        "lifecycle_stale": stale_count,
        "lifecycle_superseded": superseded_count,
        "traceability_gaps": gaps_count,
        "traceability_coverage_pct": coverage_pct,
    }

    if not present:
        status = "empty"
        exit_code = 0
    elif gov_status == "block" or gov_block > 0:
        status = "block"
        exit_code = 1
    elif gov_status == "warn" or gov_warn > 0 or stale_count > 0 or gaps_count > 0:
        status = "warn"
        exit_code = 1 if fail_on_warn else 0
    elif missing:
        status = "partial"
        exit_code = 0
    else:
        status = "pass"
        exit_code = 0

    lines = [
        "# BtDR Executive & Delivery Report",
        "",
        f"- **Status:** `{status}`",
        f"- **Sources present:** {', '.join(present) if present else 'none'}",
        f"- **Sources missing:** {', '.join(missing) if missing else 'none'}",
        "",
        "## Summary Counts",
        "",
        f"- Governance block: {gov_block}",
        f"- Governance warn: {gov_warn}",
        f"- Lifecycle stale: {stale_count}",
        f"- Lifecycle superseded: {superseded_count}",
        f"- Traceability gaps: {gaps_count}",
        f"- Traceability coverage (%): {coverage_pct}",
    ]

    if warnings:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {w}" for w in warnings)

    if top_findings:
        lines.extend(["", "## Top Governance Findings", ""])
        for item in top_findings:
            lines.append(
                f"- `[{item['severity']}]` {item['record_id']} ({item['rule']}): {item['message']}"
            )

    markdown = "\n".join(lines) + "\n"

    return ReportSummary(
        status=status,
        exit_code=exit_code,
        sources_present=present,
        sources_missing=missing,
        warnings=warnings,
        counts=counts,
        top_findings=top_findings,
        markdown=markdown,
    )
