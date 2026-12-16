#!/usr/bin/env python3
"""Traces upstream and downstream lineage for a target record in a BtDR-PRO graph."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

# Reuse the shared core graph layer so relationship semantics stay consistent
# across lineage tracing, impact analysis, and graph exports.
from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_DIRECTIONS = ("upstream", "downstream", "both")
SUPPORTED_FORMATS = ("text", "json", "mermaid")


def collect_lineage(
    graph: TraceabilityGraph,
    record_id: str,
    direction: str = "both",
    max_depth: int | None = None,
) -> dict[str, Any]:
    # Breadth-first traversal (BFS) with a visited set guards against cycles
    # in relationship graphs (such as malformed or circular supersedes/implements links).
    if direction not in SUPPORTED_DIRECTIONS:
        raise ValueError(f"Unsupported traversal direction: {direction}")

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    if record_id not in node_map:
        raise KeyError(f"Record not found in graph: {record_id}")

    # Index edges by source and target up front to avoid full scans at each BFS hop.
    outgoing: dict[str, list[GraphEdge]] = {}
    incoming: dict[str, list[GraphEdge]] = {}
    for edge in graph.edges:
        outgoing.setdefault(edge.source, []).append(edge)
        incoming.setdefault(edge.target, []).append(edge)

    visited_nodes: set[str] = {record_id}
    collected_edges: list[dict[str, Any]] = []
    seen_edge_keys: set[tuple[str, str, str | None]] = set()
    hop_distances: dict[str, int] = {record_id: 0}

    queue: deque[tuple[str, int]] = deque([(record_id, 0)])

    while queue:
        current_id, depth = queue.popleft()
        if max_depth is not None and depth >= max_depth:
            continue

        neighbors: list[tuple[str, GraphEdge, str]] = []

        # Downstream: records that depend on or elaborate upon current_id.
        if direction in ("downstream", "both"):
            for edge in outgoing.get(current_id, []):
                neighbors.append((edge.target, edge, "downstream"))

        # Upstream: parent or source records that current_id builds upon.
        if direction in ("upstream", "both"):
            for edge in incoming.get(current_id, []):
                neighbors.append((edge.source, edge, "upstream"))

        for next_id, edge, edge_dir in neighbors:
            edge_key = (edge.source, edge.target, edge.relation_type)
            if edge_key not in seen_edge_keys:
                seen_edge_keys.add(edge_key)
                collected_edges.append(
                    {
                        "source": edge.source,
                        "target": edge.target,
                        "relation": edge.relation_type or "relates",
                        "direction": edge_dir,
                        "depth": depth + 1,
                    }
                )

            if next_id not in visited_nodes and next_id in node_map:
                visited_nodes.add(next_id)
                hop_distances[next_id] = depth + 1
                queue.append((next_id, depth + 1))

    ordered_nodes = sorted(visited_nodes, key=lambda nid: (hop_distances.get(nid, 999), nid))
    return {
        "root_record": record_id,
        "direction": direction,
        "max_depth": max_depth,
        "nodes": [
            {
                **node_map[nid].to_dict(),
                "depth": hop_distances.get(nid, 0),
                "is_root": nid == record_id,
            }
            for nid in ordered_nodes
        ],
        "edges": collected_edges,
    }


def format_lineage(lineage: dict[str, Any], output_format: str) -> str:
    if output_format == "json":
        return json.dumps(lineage, indent=2, ensure_ascii=False) + "\n"

    if output_format == "mermaid":
        # Highlight the root record so the starting point stands out immediately in diagrams.
        lines = ["flowchart LR"]
        root_id = lineage["root_record"]
        for node in lineage["nodes"]:
            nid = node["id"]
            safe_id = nid.replace("-", "_").replace(".", "_")
            rtype = node.get("record_type", "RECORD")
            lines.append(f'  {safe_id}["{nid} ({rtype})"]')
            if nid == root_id:
                lines.append(f"  style {safe_id} stroke-width:3px")
        for edge in lineage["edges"]:
            src_safe = edge["source"].replace("-", "_").replace(".", "_")
            dst_safe = edge["target"].replace("-", "_").replace(".", "_")
            rel = edge["relation"]
            lines.append(f"  {src_safe} -->|{rel}| {dst_safe}")
        return "\n".join(lines) + "\n"

    if output_format == "text":
        lines = [
            f"Root record: {lineage['root_record']} (direction: {lineage['direction']})",
            f"Matched nodes: {len(lineage['nodes'])}, edges: {len(lineage['edges'])}",
            "",
            "Lineage nodes:",
        ]
        for node in lineage["nodes"]:
            marker = " [ROOT]" if node.get("is_root") else ""
            lines.append(
                f"  - {node['id']} ({node.get('record_type', '?')}, depth={node.get('depth', 0)}){marker}"
            )
        lines.append("")
        lines.append("Relationships:")
        for edge in lineage["edges"]:
            lines.append(
                f"  - [{edge['direction']}] {edge['source']} --({edge['relation']})--> {edge['target']}"
            )
        return "\n".join(lines) + "\n"

    raise ValueError(f"Unsupported output format: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    if output_path is None:
        sys.stdout.write(content)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Trace upstream/downstream lineage for a target BtDR-PRO record."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Path to the directory containing BtDR records",
    )
    parser.add_argument(
        "--record-id",
        type=str,
        required=True,
        help="Target record identifier to trace lineage from",
    )
    parser.add_argument(
        "--direction",
        choices=SUPPORTED_DIRECTIONS,
        default="both",
        help="Traversal direction: upstream, downstream, or both",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum hop depth away from the root record",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Output format: text, json, or mermaid",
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

        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        lineage = collect_lineage(
            graph=graph,
            record_id=args.record_id,
            direction=args.direction,
            max_depth=args.max_depth,
        )
        rendered = format_lineage(lineage=lineage, output_format=args.output_format)
        write_output(rendered, args.output)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
