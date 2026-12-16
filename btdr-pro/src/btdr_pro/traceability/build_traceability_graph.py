#!/usr/bin/env python3
"""Builds and exports a BtDR-PRO traceability dependency graph across profiles and formats."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Reuse the shared core layer so record parsing and base graph construction
# are not duplicated across PRO modules.
from btdr_pro.core.graph import TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_PROFILES = ("direct", "systems", "end-to-end", "all")
SUPPORTED_FORMATS = ("json", "dot", "mermaid")


def filter_graph_for_profile(
    graph: TraceabilityGraph,
    profile: str,
    record_types: set[str] | None = None,
    statuses: set[str] | None = None,
    scope: str | None = None,
) -> TraceabilityGraph:
    # Profile controls which relationship layers and node views are included:
    # - direct: immediate record-to-record relationships
    # - systems: relationships across system, component, and service layers
    # - end-to-end: full lineage chain from business/architectural intent to implementation/tests
    # - all: complete graph without profile restriction
    filtered = graph.clone()

    if profile == "direct":
        filtered.keep_only_direct_edges()
    elif profile == "systems":
        filtered.filter_by_layers({"system", "component", "service"})
    elif profile == "end-to-end":
        filtered.keep_full_lineage_edges()
    elif profile != "all":
        raise ValueError(f"Unsupported graph profile: {profile}")

    # Apply attribute filters after profile scoping so edges remain consistent
    # with the retained node set.
    if record_types or statuses or scope:
        filtered.filter_nodes(
            record_types=record_types,
            statuses=statuses,
            scope=scope,
        )

    return filtered


def render_graph(graph: TraceabilityGraph, output_format: str, profile: str) -> str:
    # Keep serialization and diagram rendering centralized so every export format
    # reflects the exact same filtered nodes and edges.
    if output_format == "json":
        payload: dict[str, Any] = {
            "profile": profile,
            "summary": {
                "nodes_count": len(graph.nodes),
                "edges_count": len(graph.edges),
            },
            "nodes": [node.to_dict() for node in graph.nodes],
            "edges": [edge.to_dict() for edge in graph.edges],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

    if output_format == "dot":
        lines = ["digraph btdr_traceability {", f"  // profile: {profile}"]
        for node in graph.nodes:
            label = f"{node.id}\\n[{node.record_type}]"
            lines.append(f'  "{node.id}" [label="{label}"];')
        for edge in graph.edges:
            rel_label = edge.relation_type or "relates"
            lines.append(f'  "{edge.source}" -> "{edge.target}" [label="{rel_label}"];')
        lines.append("}")
        return "\n".join(lines) + "\n"

    if output_format == "mermaid":
        # Left-to-right flowcharts are well suited for embedding lineage chains in Markdown docs.
        lines = [f"%% profile: {profile}", "flowchart LR"]
        for node in graph.nodes:
            safe_id = node.id.replace("-", "_").replace(".", "_")
            lines.append(f'  {safe_id}["{node.id} ({node.record_type})"]')
        for edge in graph.edges:
            src_id = edge.source.replace("-", "_").replace(".", "_")
            dst_id = edge.target.replace("-", "_").replace(".", "_")
            rel_label = f"|{edge.relation_type}|" if edge.relation_type else ""
            lines.append(f"  {src_id} -->{rel_label} {dst_id}")
        return "\n".join(lines) + "\n"

    raise ValueError(f"Unsupported output format: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    # Writing to stdout when --output is omitted allows piping directly into CI/CD steps.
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
        description="Build and export a BtDR-PRO traceability graph for a target profile."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Path to the directory containing BtDR records (Markdown/YAML)",
    )
    parser.add_argument(
        "--profile",
        choices=SUPPORTED_PROFILES,
        default="all",
        help="Graph profile: direct, systems, end-to-end, or all",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="json",
        help="Export format: json, dot, or mermaid",
    )
    parser.add_argument(
        "--types",
        type=str,
        default=None,
        help="Optional comma-separated record types (e.g., BDR,ADR,TDR)",
    )
    parser.add_argument(
        "--statuses",
        type=str,
        default=None,
        help="Optional comma-separated statuses (e.g., Accepted,Proposed)",
    )
    parser.add_argument(
        "--scope",
        type=str,
        default=None,
        help="Optional scope, system, or initiative filter",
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
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Records directory does not exist: {args.records_dir}")

        records = load_btdr_records(args.records_dir)
        base_graph = build_graph_from_records(records)
        filtered_graph = filter_graph_for_profile(
            graph=base_graph,
            profile=args.profile,
            record_types=parse_csv_set(args.types),
            statuses=parse_csv_set(args.statuses),
            scope=args.scope,
        )
        rendered = render_graph(
            graph=filtered_graph,
            output_format=args.output_format,
            profile=args.profile,
        )
        write_output(rendered, args.output)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
