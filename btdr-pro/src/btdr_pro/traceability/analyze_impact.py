#!/usr/bin/env python3
"""Analyzes downstream impact when BtDR-PRO records are modified, superseded, or deprecated."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_CHANGE_MODES = ("modify", "supersede", "deprecate")
SUPPORTED_FORMATS = ("text", "json", "markdown")

RETIRED_STATUSES = {"superseded", "deprecated", "retired"}
INACTIVE_STATUSES = {"rejected"}


def _collect_downstream_edges(graph: TraceabilityGraph, node_map: dict[str, GraphNode]) -> list[GraphEdge]:
    # Include graph edges and downstream views of node metadata references
    # (implements_bdr, implements_sdr, validates_bdr, validates_sdr, validates_adr).
    edges: list[GraphEdge] = list(graph.edges)
    seen = {(e.source, e.target, e.relation_type) for e in edges}

    for node in graph.nodes:
        meta = getattr(node, "metadata", None) or getattr(node, "attributes", None) or {}
        if not isinstance(meta, dict):
            continue
        for key in ("implements_bdr", "implements_sdr", "validates_bdr", "validates_sdr", "validates_adr"):
            raw_parents = meta.get(key)
            parents = [raw_parents] if isinstance(raw_parents, str) else list(raw_parents or [])
            for parent_id in parents:
                if isinstance(parent_id, str) and parent_id.strip() and parent_id in node_map:
                    edge_key = (parent_id.strip(), node.id, f"{key}_downstream")
                    if edge_key not in seen:
                        seen.add(edge_key)
                        edges.append(
                            GraphEdge(
                                source=parent_id.strip(),
                                target=node.id,
                                relation_type=f"{key}_downstream",
                            )
                        )
    return edges


def analyze_impact(
    graph: TraceabilityGraph,
    target_ids: list[str],
    change_mode: str = "modify",
    max_depth: int | None = None,
) -> dict[str, Any]:
    # Traverse downstream dependencies from target records to identify items requiring
    # review, lifecycle action, or remediation of broken relationship chains.
    if change_mode not in SUPPORTED_CHANGE_MODES:
        raise ValueError(f"Unsupported change mode: {change_mode}")

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    missing_targets = [tid for tid in target_ids if tid not in node_map]
    if missing_targets:
        raise KeyError(f"Records not found in graph: {', '.join(missing_targets)}")

    all_edges = _collect_downstream_edges(graph, node_map)
    outgoing: dict[str, list[GraphEdge]] = {}
    for edge in all_edges:
        outgoing.setdefault(edge.source, []).append(edge)

    visited: set[str] = set(target_ids)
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
            target_status = (target_node.status or "").strip().lower()
            if target_status in INACTIVE_STATUSES:
                continue

            risk_level = "review"
            if change_mode in ("supersede", "deprecate") and target_status not in RETIRED_STATUSES:
                risk_level = "high"

            if next_id not in visited:
                visited.add(next_id)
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
    parser.add_argument("--records-dir", type=Path, required=True, help="Path to the directory containing BtDR records")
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
    parser.add_argument("--max-depth", type=int, default=None, help="Maximum downstream impact depth")
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Report format: text, json, or markdown",
    )
    parser.add_argument("--output", type=Path, default=None, help="Optional output file path (defaults to stdout)")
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
