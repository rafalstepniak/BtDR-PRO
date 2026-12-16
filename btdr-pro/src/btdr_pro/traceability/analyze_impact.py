#!/usr/bin/env python3
"""Analyzes downstream impact when BtDR-PRO records are modified, superseded, or deprecated."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

# Reuse the shared core graph so impact evaluation operates on the exact same
# node and edge model as graph export and lineage tracing.
from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_CHANGE_MODES = ("modify", "supersede", "deprecate")
SUPPORTED_FORMATS = ("text", "json", "markdown")


def analyze_impact(
    graph: TraceabilityGraph,
    target_ids: list[str],
    change_mode: str = "modify",
    max_depth: int | None = None,
) -> dict[str, Any]:
    # Traverse downstream dependencies from target records to identify items that
    # require review, re-validation, or lifecycle action.
    if change_mode not in SUPPORTED_CHANGE_MODES:
        raise ValueError(f"Unsupported change mode: {change_mode}")

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    missing_targets = [tid for tid in target_ids if tid not in node_map]
    if missing_targets:
        raise KeyError(f"Records not found in graph: {', '.join(missing_targets)}")

    # Pre-index outgoing edges so downstream traversal does not rescan all edges per hop.
    outgoing: dict[str, list[GraphEdge]] = {}
    for edge in graph.edges:
        outgoing.setdefault(edge.source, []).append(edge)

    visited: set[str] = set(target_ids)
    hop_depth: dict[str, int] = {tid: 0 for tid in target_ids}
    queue: deque[tuple[str, int]] = deque((tid, 0) for tid in target_ids)

    impacted_items: list[dict[str, Any]] = []
    broken_chains: list[dict[str, Any]] = []

    while queue:
        current_id, depth = queue.popleft()
        if max_depth is not None and depth >= max_depth:
            continue

        for edge in outgoing.get(current_id, []):
            next_id = edge.target
            relation = edge.relation_type or "relates"

            # A missing target node indicates a broken relationship chain along the
            # impact path, which needs attention before retiring or superseding a record.
            if next_id not in node_map:
                broken_chains.append(
                    {
                        "from": current_id,
                        "to": next_id,
                        "relation": relation,
                        "depth": depth + 1,
                        "reason": "target_missing_in_graph",
                    }
                )
                continue

            target_node = node_map[next_id]
            target_status = (target_node.status or "").lower()

            # When superseding or deprecating a record, active downstream items are flagged
            # as high risk because they may become orphaned or misaligned.
            risk_level = "review"
            if change_mode in ("supersede", "deprecate") and target_status not in (
                "superseded",
                "deprecated",
                "retired",
            ):
                risk_level = "high"

            if next_id not in visited:
                visited.add(next_id)
                hop_depth[next_id] = depth + 1
                queue.append((next_id, depth + 1))

                impacted_items.append(
                    {
                        "id": next_id,
                        "record_type": target_node.record_type,
                        "status": target_node.status,
                        "caused_by": current_id,
                        "relation": relation,
                        "depth": depth + 1,
                        "risk": risk_level,
                    }
                )

    impacted_items.sort(key=lambda item: (item["depth"], item["id"]))
    return {
        "targets": target_ids,
        "change_mode": change_mode,
        "max_depth": max_depth,
        "summary": {
            "targets_count": len(target_ids),
            "impacted_count": len(impacted_items),
            "high_risk_count": sum(1 for item in impacted_items if item["risk"] == "high"),
            "broken_chains_count": len(broken_chains),
        },
        "impacted_records": impacted_items,
        "broken_chains": broken_chains,
    }


def format_report(report: dict[str, Any], output_format: str) -> str:
    if output_format == "json":
        return json.dumps(report, indent=2, ensure_ascii=False) + "\n"

    summary = report["summary"]
    targets_str = ", ".join(report["targets"])

    if output_format == "markdown":
        lines = [
            "# BtDR-PRO Impact Analysis Report",
            "",
            f"- **Target records:** `{targets_str}`",
            f"- **Change mode:** `{report['change_mode']}`",
            f"- **Impacted records:** {summary['impacted_count']}",
            f"- **High risk (action required):** {summary['high_risk_count']}",
            f"- **Broken chains:** {summary['broken_chains_count']}",
            "",
            "## Records Requiring Review",
        ]
        if not report["impacted_records"]:
            lines.append("No downstream records impacted within the selected scope.")
        else:
            lines.append("| Record | Type | Status | Depth | Risk | Edge |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for item in report["impacted_records"]:
                lines.append(
                    f"| `{item['id']}` | {item['record_type']} | {item['status'] or '-'} | "
                    f"{item['depth']} | **{item['risk']}** | `{item['caused_by']}` --({item['relation']})--> |"
                )

        if report["broken_chains"]:
            lines.extend(["", "## Broken Relationship Chains"])
            for chain in report["broken_chains"]:
                lines.append(
                    f"- `{chain['from']}` --({chain['relation']})--> `{chain['to']}` (depth {chain['depth']})"
                )

        return "\n".join(lines) + "\n"

    if output_format == "text":
        lines = [
            f"Target records: {targets_str} (mode: {report['change_mode']})",
            (
                f"Impacted: {summary['impacted_count']} | "
                f"High risk: {summary['high_risk_count']} | "
                f"Broken chains: {summary['broken_chains_count']}"
            ),
            "",
            "Items to review:",
        ]
        for item in report["impacted_records"]:
            lines.append(
                f"  - [{item['risk'].upper()}] {item['id']} ({item['record_type']}, "
                f"depth={item['depth']}, via={item['caused_by']} [{item['relation']}])"
            )
        if report["broken_chains"]:
            lines.append("")
            lines.append("Broken chains:")
            for chain in report["broken_chains"]:
                lines.append(
                    f"  - {chain['from']} --({chain['relation']})--> {chain['to']} (missing target node)"
                )
        return "\n".join(lines) + "\n"

    raise ValueError(f"Unsupported report format: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    if output_path is None:
        sys.stdout.write(content)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def parse_target_ids(raw_values: list[str]) -> list[str]:
    # Support both repeated --record-id flags and comma-separated identifiers.
    ids: list[str] = []
    for raw in raw_values:
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in ids:
                ids.append(cleaned)
    return ids


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze downstream impact when modifying, superseding, or deprecating BtDR-PRO records."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Path to the directory containing BtDR records",
    )
    parser.add_argument(
        "--record-id",
        dest="record_ids",
        type=str,
        action="append",
        required=True,
        help="Target record ID (can be passed multiple times or comma-separated)",
    )
    parser.add_argument(
        "--mode",
        dest="change_mode",
        choices=SUPPORTED_CHANGE_MODES,
        default="modify",
        help="Change scenario: modify, supersede, or deprecate",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum downstream impact depth",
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
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if args.max_depth is not None and args.max_depth < 0:
            raise ValueError("--max-depth cannot be negative.")
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Records directory does not exist: {args.records_dir}")

        target_ids = parse_target_ids(args.record_ids)
        if not target_ids:
            raise ValueError("Provide at least one valid --record-id.")

        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        report = analyze_impact(
            graph=graph,
            target_ids=target_ids,
            change_mode=args.change_mode,
            max_depth=args.max_depth,
        )
        rendered = format_report(report=report, output_format=args.output_format)
        write_output(rendered, args.output)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
