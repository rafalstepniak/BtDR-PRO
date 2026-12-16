#!/usr/bin/env python3
"""Śledzi linię pochodzenia i powiązań (lineage) wybranego rekordu w grafie BtDR-PRO."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

# Bazujemy na współdzielonym grafie z core, aby uniknąć ponownego parsowania relacji
# i zachować identyczną definicję krawędzi w analizie lineage, wpływu i eksportach.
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
    # Przechodzenie wszerz (BFS) z kontrolą odwiedzonych węzłów chroni przed pętlami
    # w powiązaniach (np. przy błędach lub cyklach w relacjach supersedes/implements).
    if direction not in SUPPORTED_DIRECTIONS:
        raise ValueError(f"Nieobsługiwany kierunek śledzenia: {direction}")

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    if record_id not in node_map:
        raise KeyError(f"Nie znaleziono rekordu w grafie: {record_id}")

    # Indeksujemy krawędzie po źródle i celu, aby nie skanować pełnej listy na każdym kroku BFS.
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

        # Downstream: rekordy, które zależą od current_id lub rozwijają jego realizację/testy.
        if direction in ("downstream", "both"):
            for edge in outgoing.get(current_id, []):
                neighbors.append((edge.target, edge, "downstream"))

        # Upstream: rekordy nadrzędne / źródłowe, na których opiera się current_id.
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
        # Podświetlamy rekord startowy (root), aby od razu wskazać punkt odniesienia na diagramie.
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
            f"Rekord bazowy: {lineage['root_record']} (kierunek: {lineage['direction']})",
            f"Liczba powiązanych węzłów: {len(lineage['nodes'])}, krawędzi: {len(lineage['edges'])}",
            "",
            "Węzły w linii powiązań:",
        ]
        for node in lineage["nodes"]:
            marker = " [ROOT]" if node.get("is_root") else ""
            lines.append(
                f"  - {node['id']} ({node.get('record_type', '?')}, głębokość={node.get('depth', 0)}){marker}"
            )
        lines.append("")
        lines.append("Relacje:")
        for edge in lineage["edges"]:
            lines.append(
                f"  - [{edge['direction']}] {edge['source']} --({edge['relation']})--> {edge['target']}"
            )
        return "\n".join(lines) + "\n"

    raise ValueError(f"Nieobsługiwany format wyjściowy: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    if output_path is None:
        sys.stdout.write(content)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Śledzi linię powiązań (upstream/downstream) dla wskazanego rekordu BtDR-PRO."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Ścieżka do katalogu z rekordami BtDR",
    )
    parser.add_argument(
        "--record-id",
        type=str,
        required=True,
        help="Identyfikator rekordu, dla którego ma zostać wyznaczona linia powiązań",
    )
    parser.add_argument(
        "--direction",
        choices=SUPPORTED_DIRECTIONS,
        default="both",
        help="Kierunek przechodzenia grafu: upstream, downstream lub both",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maksymalna liczba przeskoków (hopów) od rekordu początkowego",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Format wyniku: text, json lub mermaid",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Opcjonalny plik wyjściowy (domyślnie stdout)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if args.max_depth is not None and args.max_depth < 0:
            raise ValueError("--max-depth nie może być liczbą ujemną.")
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Katalog rekordów nie istnieje: {args.records_dir}")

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
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
