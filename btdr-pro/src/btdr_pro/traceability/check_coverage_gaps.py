#!/usr/bin/env python3
"""Detects relationship coverage gaps aligned with the BtDR Framework specification."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.graph import GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_FORMATS = ("text", "json", "markdown")
SUPPORTED_PROFILES = ("autonomous", "direct", "systems", "end-to-end", "custom")
LINKAGE_KEYS = (
    "implements_bdr",
    "implements_sdr",
    "validates_bdr",
    "validates_sdr",
    "validates_adr",
)
RETIRED_STATUSES = {"superseded", "deprecated", "retired"}
INACTIVE_STATUSES = {"rejected"}


def _is_autonomous_record(node: GraphNode) -> bool:
    meta = node.metadata if isinstance(node.metadata, dict) else {}
    raw = meta.get("autonomous")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {"true", "1", "yes"}
    return False


def _related_record_types(
    node: GraphNode,
    graph: TraceabilityGraph,
    node_map: dict[str, GraphNode],
) -> set[str]:
    related: set[str] = set()
    for edge in graph.outgoing_edges(node.id):
        target = node_map.get(edge.target)
        if target and target.record_type:
            related.add(target.record_type.upper())

    for candidate in graph.nodes:
        if candidate.id == node.id:
            continue
        meta = candidate.metadata if isinstance(candidate.metadata, dict) else {}
        for key in LINKAGE_KEYS:
            raw_refs = meta.get(key)
            refs = [raw_refs] if isinstance(raw_refs, str) else list(raw_refs or [])
            if node.id in {str(r).strip() for r in refs} and candidate.record_type:
                related.add(candidate.record_type.upper())
    return related


def _has_successor_link(node: GraphNode, graph: TraceabilityGraph) -> bool:
    for edge in graph.outgoing_edges(node.id):
        rel = (edge.relation_type or "").lower()
        if (
            rel in {"superseded_by", "replaced_by", "supersedes"}
            or "supersed" in rel
            or "replac" in rel
        ):
            return True
    for edge in graph.incoming_edges(node.id):
        if (edge.relation_type or "").lower() == "supersedes":
            return True

    meta = node.metadata if isinstance(node.metadata, dict) else {}
    if meta.get("superseded_by"):
        return True

    for other in graph.nodes:
        if other.id == node.id:
            continue
        ometa = other.metadata if isinstance(other.metadata, dict) else {}
        if str(ometa.get("supersedes") or "").strip() == node.id:
            return True
    return False


def _resolve_profile_expectations(
    profile: str,
    require_bdr_targets: set[str] | None,
    require_adr_targets: set[str] | None,
    require_sdr_targets: set[str] | None,
) -> tuple[set[str], set[str], set[str]]:
    if profile == "autonomous":
        return set(), set(), set()
    if profile == "direct":
        return (
            {t.upper() for t in (require_bdr_targets or {"ADR"})},
            {t.upper() for t in (require_adr_targets or set())},
            set(),
        )
    if profile == "systems":
        return (
            {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})},
            set(),
            {t.upper() for t in (require_sdr_targets or {"ADR"})},
        )
    if profile == "end-to-end":
        return (
            {t.upper() for t in (require_bdr_targets or {"SDR"})},
            {t.upper() for t in (require_adr_targets or {"TDR"})},
            {t.upper() for t in (require_sdr_targets or {"ADR"})},
        )
    return (
        {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})},
        {t.upper() for t in (require_adr_targets or {"TDR"})},
        {t.upper() for t in (require_sdr_targets or set())},
    )


def detect_coverage_gaps(
    graph: TraceabilityGraph,
    profile: str = "custom",
    require_bdr_targets: set[str] | None = None,
    require_adr_targets: set[str] | None = None,
    require_sdr_targets: set[str] | None = None,
    strict_errors: bool = False,
) -> dict[str, Any]:
    if profile not in SUPPORTED_PROFILES:
        raise ValueError(f"Unsupported audit profile: {profile}")

    bdr_expected, adr_expected, sdr_expected = _resolve_profile_expectations(
        profile=profile,
        require_bdr_targets=require_bdr_targets,
        require_adr_targets=require_adr_targets,
        require_sdr_targets=require_sdr_targets,
    )

    graph._ensure_index()
    node_map = graph._nodes_by_id
    gaps: list[dict[str, Any]] = []
    bdr_severity = "error" if strict_errors else "warning"

    for node in graph.nodes:
        rtype = (node.record_type or "").upper()
        status = (node.status or "").strip().lower()
        is_autonomous = _is_autonomous_record(node)

        is_retired = status in RETIRED_STATUSES
        is_rejected = status in INACTIVE_STATUSES

        if not is_retired and not is_rejected and not is_autonomous:
            related_types = _related_record_types(node, graph, node_map)
            for rec_type, expected, rule, sev in (
                ("BDR", bdr_expected, "bdr_missing_downstream_coverage", bdr_severity),
                ("SDR", sdr_expected, "sdr_missing_downstream_coverage", "warning"),
                ("ADR", adr_expected, "adr_missing_downstream_coverage", "warning"),
            ):
                if rtype == rec_type and expected:
                    missing = sorted(expected - related_types)
                    if missing:
                        gaps.append(
                            {
                                "record_id": node.id,
                                "record_type": rtype,
                                "status": node.status,
                                "rule": rule,
                                "severity": sev,
                                "missing_target_types": missing,
                                "message": (
                                    f"{rtype} {node.id} is missing links to required types: "
                                    f"{', '.join(missing)}"
                                ),
                            }
                        )

        if status == "superseded" and not _has_successor_link(node, graph):
            gaps.append(
                {
                    "record_id": node.id,
                    "record_type": rtype,
                    "status": node.status,
                    "rule": "superseded_record_missing_successor",
                    "severity": "warning",
                    "missing_target_types": [],
                    "message": (
                        f"Record {node.id} has status 'Superseded' without a successor link."
                    ),
                }
            )

    gaps.sort(
        key=lambda item: (0 if item["severity"] == "error" else 1, item["record_id"], item["rule"])
    )
    errors_count = sum(1 for g in gaps if g["severity"] == "error")
    warnings_count = sum(1 for g in gaps if g["severity"] == "warning")

    return {
        "profile": profile,
        "summary": {
            "total_records": len(graph.nodes),
            "gaps_count": len(gaps),
            "errors_count": errors_count,
            "warnings_count": warnings_count,
        },
        "gaps": gaps,
    }


def format_report(report: dict[str, Any], output_format: str) -> str:
    if output_format == "json":
        return json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    summary = report["summary"]
    if output_format == "markdown":
        lines = [
            "# BtDR-PRO Coverage Gaps Report",
            "",
            f"- **Profile:** `{report['profile']}`",
            f"- **Analyzed records:** {summary['total_records']}",
            f"- **Total gaps:** {summary['gaps_count']}",
            f"- **Errors:** {summary['errors_count']}",
            f"- **Warnings:** {summary['warnings_count']}",
            "",
        ]
        if not report["gaps"]:
            lines.append("No relationship coverage gaps detected.")
        else:
            lines.append("| Record | Type | Rule | Severity | Details |")
            lines.append("| --- | --- | --- | --- | --- |")
            for gap in report["gaps"]:
                lines.append(
                    f"| `{gap['record_id']}` | {gap['record_type'] or '-'} | `{gap['rule']}` | "
                    f"**{gap['severity']}** | {gap['message']} |"
                )
        return "\n".join(lines) + "\n"
    if output_format == "text":
        header = (
            f"Profile: {report['profile']} | Records: {summary['total_records']} | "
            f"Gaps: {summary['gaps_count']} (errors: {summary['errors_count']}, "
            f"warnings: {summary['warnings_count']})"
        )
        lines = [header]
        for gap in report["gaps"]:
            lines.append(
                f"  - [{gap['severity'].upper()}] {gap['record_id']} ({gap['rule']}): {gap['message']}"
            )
        return "\n".join(lines) + "\n"
    raise ValueError(f"Unsupported report format: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    if output_path is None:
        sys.stdout.write(content)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def parse_csv_set(raw_value: str | None) -> set[str] | None:
    if not raw_value:
        return None
    items = {part.strip() for part in raw_value.split(",") if part.strip()}
    return items or None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check BtDR-PRO relationship coverage gaps.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--profile", choices=SUPPORTED_PROFILES, default="autonomous")
    parser.add_argument("--bdr-targets", type=str, default=None)
    parser.add_argument("--sdr-targets", type=str, default=None)
    parser.add_argument("--adr-targets", type=str, default=None)
    parser.add_argument("--strict-errors", action="store_true")
    parser.add_argument("--format", dest="output_format", choices=SUPPORTED_FORMATS, default="text")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--fail-on-gaps", action="store_true")
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("traceability", require_signature=not args.allow_unsigned)
        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        report = detect_coverage_gaps(
            graph=graph,
            profile=args.profile,
            require_bdr_targets=parse_csv_set(args.bdr_targets),
            require_adr_targets=parse_csv_set(args.adr_targets),
            require_sdr_targets=parse_csv_set(args.sdr_targets),
            strict_errors=args.strict_errors,
        )
        write_output(format_report(report, args.output_format), args.output)
        if args.fail_on_gaps and report["summary"]["gaps_count"] > 0:
            return 1
    except (FileNotFoundError, NotADirectoryError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
