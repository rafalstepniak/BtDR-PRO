#!/usr/bin/env python3
"""Detects relationship coverage gaps across a BtDR-PRO traceability graph."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Reuse the shared core graph so coverage auditing evaluates the exact same
# nodes and edges used by graph export, lineage tracing, and impact analysis.
from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_FORMATS = ("text", "json", "markdown")


def _outgoing_targets_by_type(
    record_id: str,
    outgoing: dict[str, list[GraphEdge]],
    node_map: dict[str, GraphNode],
) -> set[str]:
    # Collect target record types referenced by outgoing edges from record_id.
    targets: set[str] = set()
    for edge in outgoing.get(record_id, []):
        target_node = node_map.get(edge.target)
        if target_node and target_node.record_type:
            targets.add(target_node.record_type.upper())
    return targets


def _has_successor_edge(record_id: str, outgoing: dict[str, list[GraphEdge]]) -> bool:
    # Check whether a retired record declares a successor relationship (e.g., superseded_by).
    successor_relations = {"superseded_by", "replaced_by", "supersedes"}
    for edge in outgoing.get(record_id, []):
        rel = (edge.relation_type or "").lower()
        if rel in successor_relations or "supersed" in rel or "replac" in rel:
            return True
    return False


def detect_coverage_gaps(
    graph: TraceabilityGraph,
    require_bdr_targets: set[str] | None = None,
    require_adr_targets: set[str] | None = None,
) -> dict[str, Any]:
    # Coverage rules are configurable so projects can enforce full BDR -> SDR/ADR -> TDR
    # chains or lighter topologies without separate TDR records.
    bdr_expected = {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})}
    adr_expected = {t.upper() for t in (require_adr_targets or {"TDR"})}

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    outgoing: dict[str, list[GraphEdge]] = {}
    for edge in graph.edges:
        outgoing.setdefault(edge.source, []).append(edge)

    gaps: list[dict[str, Any]] = []

    for node in graph.nodes:
        rtype = (node.record_type or "").upper()
        status = (node.status or "").lower()
        outgoing_types = _outgoing_targets_by_type(node.id, outgoing, node_map)

        # Skip forward coverage checks on retired records, while still requiring
        # superseded/deprecated records to point to a successor.
        is_retired = status in ("superseded", "deprecated", "retired")

        if rtype == "BDR" and not is_retired:
            missing_types = sorted(bdr_expected - outgoing_types)
            if missing_types:
                gaps.append(
                    {
                        "record_id": node.id,
                        "record_type": rtype,
                        "status": node.status,
                        "rule": "bdr_missing_downstream_coverage",
                        "severity": "error",
                        "missing_target_types": missing_types,
                        "message": f"BDR {node.id} is missing links to required types: {', '.join(missing_types)}",
                    }
                )

        if rtype == "ADR" and not is_retired:
            missing_types = sorted(adr_expected - outgoing_types)
            if missing_types:
                gaps.append(
                    {
                        "record_id": node.id,
                        "record_type": rtype,
                        "status": node.status,
                        "rule": "adr_missing_downstream_coverage",
                        "severity": "warning",
                        "missing_target_types": missing_types,
                        "message": f"ADR {node.id} is missing links to required types: {', '.join(missing_types)}",
                    }
                )

        if status in ("superseded", "deprecated") and not _has_successor_edge(node.id, outgoing):
            gaps.append(
                {
                    "record_id": node.id,
                    "record_type": rtype,
                    "status": node.status,
                    "rule": "retired_record_missing_successor",
                    "severity": "error",
                    "missing_target_types": [],
                    "message": f"Record {node.id} has status '{node.status}' without a successor relationship.",
                }
            )

    gaps.sort(key=lambda item: (0 if item["severity"] == "error" else 1, item["record_id"], item["rule"]))
    errors_count = sum(1 for g in gaps if g["severity"] == "error")
    warnings_count = sum(1 for g in gaps if g["severity"] == "warning")

    return {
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
        lines = [
            (
                f"Records: {summary['total_records']} | Gaps: {summary['gaps_count']} "
                f"(errors: {summary['errors_count']}, warnings: {summary['warnings_count']})"
            )
        ]
        for gap in report["gaps"]:
            lines.append(f"  - [{gap['severity'].upper()}] {gap['record_id']} ({gap['rule']}): {gap['message']}")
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
    parser = argparse.ArgumentParser(
        description="Check relationship coverage gaps (BDR, ADR, superseded/deprecated) in BtDR-PRO."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Path to the directory containing BtDR records",
    )
    parser.add_argument(
        "--bdr-targets",
        type=str,
        default="SDR,ADR",
        help="Required target record types for BDR records (default: SDR,ADR)",
    )
    parser.add_argument(
        "--adr-targets",
        type=str,
        default="TDR",
        help="Required target record types for ADR records (default: TDR)",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Report format: text, json, or markdown",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output file path (defaults to stdout)",
    )
    parser.add_argument(
        "--fail-on-gaps",
        action="store_true",
        help="Exit with code 1 if any coverage gaps are found",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Records directory does not exist: {args.records_dir}")

        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        report = detect_coverage_gaps(
            graph=graph,
            require_bdr_targets=parse_csv_set(args.bdr_targets),
            require_adr_targets=parse_csv_set(args.adr_targets),
        )
        rendered = format_report(report=report, output_format=args.output_format)
        write_output(rendered, args.output)

        # In CI/CD pipelines, --fail-on-gaps blocks builds when coverage gaps remain.
        if args.fail_on_gaps and report["summary"]["gaps_count"] > 0:
            return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
