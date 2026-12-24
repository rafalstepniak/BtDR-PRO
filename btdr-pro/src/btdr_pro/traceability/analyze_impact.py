#!/usr/bin/env python3
"""Analyzes downstream impact when BtDR-PRO records are modified, superseded, or deprecated."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

from btdr_pro.core.graph import (
    EVOLUTION_KEYS,
    GraphEdge,
    GraphNode,
    TraceabilityGraph,
    build_graph_from_records,
)
from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_CHANGE_MODES = ("modify", "supersede", "deprecate")
SUPPORTED_FORMATS = ("text", "json", "markdown")

RETIRED_STATUSES = {"superseded", "deprecated", "retired"}
INACTIVE_STATUSES = {"rejected"}
LINKAGE_KEYS = (
    "implements_bdr",
    "implements_sdr",
    "validates_bdr",
    "validates_sdr",
    "validates_adr",
)


def _collect_downstream_edges(
    graph: TraceabilityGraph,
    node_map: dict[str, GraphNode],
    include_evolution: bool,
) -> list[GraphEdge]:
    edges: list[GraphEdge] = []
    seen: set[tuple[str, str, str | None]] = set()

    for edge in graph.edges:
        if not include_evolution and edge.relation_type in EVOLUTION_KEYS:
            continue
        edge_key = (edge.source, edge.target, edge.relation_type)
        if edge_key not in seen:
            seen.add(edge_key)
            edges.append(edge)

    for node in graph.nodes:
        meta = node.metadata if isinstance(node.metadata, dict) else {}
        for linkage_key in LINKAGE_KEYS:
            raw_parents = meta.get(linkage_key)
            parents = [raw_parents] if isinstance(raw_parents, str) else list(raw_parents or [])
            for parent_id in parents:
                if isinstance(parent_id, str) and parent_id.strip() and parent_id in node_map:
                    parent = parent_id.strip()
                    rel = f"{linkage_key}_downstream"
                    key_tuple = (parent, node.id, rel)
                    if key_tuple not in seen:
                        seen.add(key_tuple)
                        edges.append(GraphEdge(source=parent, target=node.id, relation_type=rel))
    return edges


def analyze_impact(
    graph: TraceabilityGraph,
    target_ids: list[str],
    change_mode: str = "modify",
    max_depth: int | None = None,
    include_evolution: bool = False,
) -> dict[str, Any]:
    if change_mode not in SUPPORTED_CHANGE_MODES:
        raise ValueError(f"Unsupported change mode: {change_mode}")
    if max_depth is not None and max_depth < 0:
        raise ValueError("max_depth cannot be negative.")

    graph._ensure_index()
    node_map = graph._nodes_by_id
    missing_targets = [tid for tid in target_ids if tid not in node_map]
    if missing_targets:
        raise KeyError(f"Records not found in graph: {', '.join(missing_targets)}")

    all_edges = _collect_downstream_edges(graph, node_map, include_evolution=include_evolution)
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
        "include_evolution": include_evolution,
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
                f"Impacted: {summary['impacted_count']} | High risk: {summary['high_risk_count']} | "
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
            lines.extend(["", "Broken chains:"])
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
    parser = argparse.ArgumentParser(description="Analyze downstream impact for BtDR-PRO records.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument(
        "--record-id", dest="record_ids", type=str, action="append", required=True
    )
    parser.add_argument(
        "--mode", dest="change_mode", choices=SUPPORTED_CHANGE_MODES, default="modify"
    )
    parser.add_argument("--max-depth", type=int, default=None)
    parser.add_argument(
        "--include-evolution", action="store_true", help="Include supersedes/superseded_by edges"
    )
    parser.add_argument(
        "--format", dest="output_format", choices=SUPPORTED_FORMATS, default="text"
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("traceability", require_signature=not args.allow_unsigned)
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
            include_evolution=args.include_evolution,
        )
        write_output(format_report(report, args.output_format), args.output)
    except (FileNotFoundError, NotADirectoryError, KeyError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
