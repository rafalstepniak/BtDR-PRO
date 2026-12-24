#!/usr/bin/env python3
"""Traces upstream and downstream lineage for a target record per the BtDR Framework specification."""

from __future__ import annotations

import argparse
import hashlib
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

SUPPORTED_DIRECTIONS = ("upstream", "downstream", "both")
SUPPORTED_FORMATS = ("text", "json", "mermaid")
LINKAGE_METADATA_KEYS = (
    "implements_bdr",
    "implements_sdr",
    "validates_bdr",
    "validates_sdr",
    "validates_adr",
)


def _mermaid_node_id(record_id: str, used_ids: dict[str, str]) -> str:
    base = "".join(ch if ch.isalnum() else "_" for ch in record_id).strip("_") or "node"
    if not base[0].isalpha():
        base = f"n_{base}"
    existing = used_ids.get(base)
    if existing is None or existing == record_id:
        used_ids[base] = record_id
        return base
    digest = hashlib.sha256(record_id.encode("utf-8")).hexdigest()[:6]
    unique_id = f"{base}_{digest}"
    used_ids[unique_id] = record_id
    return unique_id


def _build_effective_edges(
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
        for linkage_key in LINKAGE_METADATA_KEYS:
            raw_targets = meta.get(linkage_key)
            targets = [raw_targets] if isinstance(raw_targets, str) else list(raw_targets or [])
            for target_id in targets:
                if isinstance(target_id, str) and target_id.strip() and target_id in node_map:
                    dst = target_id.strip()
                    key_tuple = (node.id, dst, linkage_key)
                    if key_tuple not in seen:
                        seen.add(key_tuple)
                        edges.append(GraphEdge(source=node.id, target=dst, relation_type=linkage_key))
    return edges


def collect_lineage(
    graph: TraceabilityGraph,
    record_id: str,
    direction: str = "both",
    max_depth: int | None = None,
    include_evolution: bool = True,
) -> dict[str, Any]:
    if direction not in SUPPORTED_DIRECTIONS:
        raise ValueError(f"Unsupported traversal direction: {direction}")
    if max_depth is not None and max_depth < 0:
        raise ValueError("max_depth cannot be negative.")

    graph._ensure_index()
    node_map = graph._nodes_by_id
    if record_id not in node_map:
        raise KeyError(f"Record not found in graph: {record_id}")

    all_edges = _build_effective_edges(graph, node_map, include_evolution=include_evolution)
    outgoing: dict[str, list[GraphEdge]] = {}
    incoming: dict[str, list[GraphEdge]] = {}
    for edge in all_edges:
        outgoing.setdefault(edge.source, []).append(edge)
        incoming.setdefault(edge.target, []).append(edge)

    visited_nodes: set[str] = {record_id}
    collected_edges: list[dict[str, Any]] = []
    seen_edge_keys: set[tuple[str, str, str | None, str]] = set()
    hop_distances: dict[str, int] = {record_id: 0}
    queue: deque[tuple[str, int]] = deque([(record_id, 0)])

    while queue:
        current_id, depth = queue.popleft()
        if max_depth is not None and depth >= max_depth:
            continue

        neighbors: list[tuple[str, GraphEdge, str]] = []
        if direction in ("downstream", "both"):
            for edge in outgoing.get(current_id, []):
                neighbors.append((edge.target, edge, "downstream"))
        if direction in ("upstream", "both"):
            for edge in incoming.get(current_id, []):
                neighbors.append((edge.source, edge, "upstream"))

        for next_id, edge, edge_dir in neighbors:
            edge_key = (edge.source, edge.target, edge.relation_type, edge_dir)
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
        "include_evolution": include_evolution,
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
        lines = ["flowchart LR"]
        root_id = lineage["root_record"]
        used_ids: dict[str, str] = {}
        node_to_mermaid: dict[str, str] = {}
        for node in lineage["nodes"]:
            nid = node["id"]
            mid = _mermaid_node_id(nid, used_ids)
            node_to_mermaid[nid] = mid
            lines.append(f'  {mid}["{nid} ({node.get("record_type", "RECORD")})"]')
            if nid == root_id:
                lines.append(f"  style {mid} stroke-width:3px")
        for edge in lineage["edges"]:
            src_id = node_to_mermaid.get(edge["source"]) or _mermaid_node_id(
                edge["source"], used_ids
            )
            dst_id = node_to_mermaid.get(edge["target"]) or _mermaid_node_id(
                edge["target"], used_ids
            )
            lines.append(f"  {src_id} -->|{edge['relation']}| {dst_id}")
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
        lines.extend(["", "Relationships:"])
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
        description="Trace upstream/downstream lineage for a BtDR-PRO record."
    )
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--record-id", type=str, required=True)
    parser.add_argument("--direction", choices=SUPPORTED_DIRECTIONS, default="both")
    parser.add_argument("--max-depth", type=int, default=None)
    parser.add_argument(
        "--exclude-evolution", action="store_true", help="Exclude supersedes/superseded_by edges"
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
        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        lineage = collect_lineage(
            graph=graph,
            record_id=args.record_id,
            direction=args.direction,
            max_depth=args.max_depth,
            include_evolution=not args.exclude_evolution,
        )
        write_output(format_lineage(lineage, args.output_format), args.output)
    except (FileNotFoundError, NotADirectoryError, KeyError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
