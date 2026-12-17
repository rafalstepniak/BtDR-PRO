#!/usr/bin/env python3
"""Detects relationship coverage gaps aligned with the BtDR Framework specification."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_FORMATS = ("text", "json", "markdown")
SUPPORTED_PROFILES = ("autonomous", "direct", "systems", "end-to-end", "custom")


def _related_record_types(
    node: GraphNode,
    graph: TraceabilityGraph,
    node_map: dict[str, GraphNode],
) -> set[str]:
    # Collect related record types from outgoing graph edges as well as downstream
    # or verification records referencing this node (implements_*, validates_*).
    related: set[str] = set()
    outgoing_by_src: dict[str, list[GraphEdge]] = {}
    for edge in graph.edges:
        outgoing_by_src.setdefault(edge.source, []).append(edge)

    for edge in outgoing_by_src.get(node.id, []):
        target = node_map.get(edge.target)
        if target and target.record_type:
            related.add(target.record_type.upper())

    for candidate in graph.nodes:
        if candidate.id == node.id:
            continue
        meta = getattr(candidate, "metadata", None) or getattr(candidate, "attributes", None) or {}
        if not isinstance(meta, dict):
            continue
        for key in ("implements_bdr", "implements_sdr", "validates_bdr", "validates_sdr", "validates_adr"):
            raw_refs = meta.get(key)
            refs = [raw_refs] if isinstance(raw_refs, str) else list(raw_refs or [])
            if node.id in [str(r).strip() for r in refs] and candidate.record_type:
                related.add(candidate.record_type.upper())

    return related


def _has_successor_link(node: GraphNode, graph: TraceabilityGraph) -> bool:
    # Check successor relationships (superseded_by / supersedes / replaced_by)
    # across both graph edges and record metadata.
    successor_relations = {"superseded_by", "replaced_by", "supersedes"}
    for edge in graph.edges:
        if edge.source == node.id:
            rel = (edge.relation_type or "").lower()
            if rel in successor_relations or "supersed" in rel or "replac" in rel:
                return True
        if edge.target == node.id and (edge.relation_type or "").lower() == "supersedes":
            return True

    meta = getattr(node, "metadata", None) or getattr(node, "attributes", None) or {}
    if isinstance(meta, dict) and meta.get("superseded_by"):
        return True

    for other in graph.nodes:
        if other.id == node.id:
            continue
        ometa = getattr(other, "metadata", None) or getattr(other, "attributes", None) or {}
        if isinstance(ometa, dict) and str(ometa.get("supersedes") or "").strip() == node.id:
            return True

    return False


def detect_coverage_gaps(
    graph: TraceabilityGraph,
    profile: str = "custom",
    require_bdr_targets: set[str] | None = None,
    require_adr_targets: set[str] | None = None,
    require_sdr_targets: set[str] | None = None,
) -> dict[str, Any]:
    # Gap rules honor BtDR Framework profiles and decision lifecycle states:
    # - 'autonomous' skips cross-registry requirements,
    # - 'rejected' records are excluded from forward coverage checks,
    # - 'superseded' and 'deprecated' records must declare a successor link.
    if profile not in SUPPORTED_PROFILES:
        raise ValueError(f"Unsupported audit profile: {profile}")

    if profile == "autonomous":
        bdr_expected: set[str] = set()
        adr_expected: set[str] = set()
        sdr_expected: set[str] = set()
    elif profile == "direct":
        bdr_expected = {t.upper() for t in (require_bdr_targets or {"ADR"})}
        adr_expected = {t.upper() for t in (require_adr_targets or set())}
        sdr_expected = set()
    elif profile == "systems":
        bdr_expected = {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})}
        adr_expected = set()
        sdr_expected = {t.upper() for t in (require_sdr_targets or {"ADR"})}
    elif profile == "end-to-end":
        bdr_expected = {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})}
        adr_expected = {t.upper() for t in (require_adr_targets or {"TDR"})}
        sdr_expected = {t.upper() for t in (require_sdr_targets or {"ADR"})}
    else:
        bdr_expected = {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})}
        adr_expected = {t.upper() for t in (require_adr_targets or {"TDR"})}
        sdr_expected = {t.upper() for t in (require_sdr_targets or set())}

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    gaps: list[dict[str, Any]] = []

    for node in graph.nodes:
        rtype = (node.record_type or "").upper()
        status = (node.status or "").strip().lower()
        related_types = _related_record_types(node, graph, node_map)

        is_retired = status in ("superseded", "deprecated", "retired")
        is_rejected = status == "rejected"

        if not is_retired and not is_rejected:
            if rtype == "BDR" and bdr_expected:
                missing_types = sorted(bdr_expected - related_types)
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

            if rtype == "SDR" and sdr_expected:
                missing_types = sorted(sdr_expected - related_types)
                if missing_types:
                    gaps.append(
                        {
                            "record_id": node.id,
                            "record_type": rtype,
                            "status": node.status,
                            "rule": "sdr_missing_downstream_coverage",
                            "severity": "warning",
                            "missing_target_types": missing_types,
                            "message": f"SDR {node.id} is missing links to required types: {', '.join(missing_types)}",
                        }
                    )

            if rtype == "ADR" and adr_expected:
                missing_types = sorted(adr_expected - related_types)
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

        if status in ("superseded", "deprecated") and not _has_successor_link(node, graph):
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
        lines = [
            (
                f"Profile: {report['profile']} | Records: {summary['total_records']} | "
                f"Gaps: {summary['gaps_count']} (errors: {summary['errors_count']}, warnings: {summary['warnings_count']})"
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
        description="Check relationship coverage gaps aligned with the BtDR Framework specification."
    )
    parser.add_argument("--records-dir", type=Path, required=True, help="Path to the directory containing BtDR records")
    parser.add_argument(
        "--profile",
        choices=SUPPORTED_PROFILES,
        default="custom",
        help="Audit profile: autonomous, direct, systems, end-to-end, or custom",
    )
    parser.add_argument("--bdr-targets", type=str, default=None, help="Required target types for BDR (e.g., SDR,ADR)")
    parser.add_argument("--sdr-targets", type=str, default=None, help="Required target types for SDR (e.g., ADR)")
    parser.add_argument("--adr-targets", type=str, default=None, help="Required target types for ADR (e.g., TDR)")
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Report format: text, json, or markdown",
    )
    parser.add_argument("--output", type=Path, default=None, help="Optional output file path (defaults to stdout)")
    parser.add_argument("--fail-on-gaps", action="store_true", help="Exit with code 1 if any coverage gaps are found")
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
            profile=args.profile,
            require_bdr_targets=parse_csv_set(args.bdr_targets),
            require_adr_targets=parse_csv_set(args.adr_targets),
            require_sdr_targets=parse_csv_set(args.sdr_targets),
        )
        rendered = format_report(report=report, output_format=args.output_format)
        write_output(rendered, args.output)

        if args.fail_on_gaps and report["summary"]["gaps_count"] > 0:
            return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
