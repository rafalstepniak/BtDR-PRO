#!/usr/bin/env python3
"""Builds and exports a BtDR-PRO traceability graph aligned with the BtDR Framework specification."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.graph import GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_PROFILES = ("autonomous", "direct", "systems", "end-to-end", "all")
SUPPORTED_FORMATS = ("json", "dot", "mermaid")

PROFILE_RECORD_TYPES: dict[str, set[str]] = {
    "autonomous": {"BDR", "SDR", "ADR", "TDR"},
    "direct": {"BDR", "ADR"},
    "systems": {"BDR", "SDR", "ADR"},
    "end-to-end": {"BDR", "SDR", "ADR", "TDR"},
}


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


def _node_matches_scope(node: GraphNode, scope: str) -> bool:
    needle = scope.strip().lower()
    if not needle:
        return True

    meta = node.metadata if isinstance(node.metadata, dict) else {}
    candidates: list[str] = []
    for key in ("scope", "layer", "domain", "system"):
        val = meta.get(key)
        if isinstance(val, str):
            candidates.append(val)

    for list_key in ("tags", "business_initiatives", "regulatory_refs", "owners"):
        val = meta.get(list_key)
        if isinstance(val, (list, tuple, set)):
            candidates.extend(str(item) for item in val if item is not None)

    return any(needle in item.lower() for item in candidates)


def filter_graph_for_profile(
    graph: TraceabilityGraph,
    profile: str,
    record_types: set[str] | None = None,
    statuses: set[str] | None = None,
    scope: str | None = None,
) -> TraceabilityGraph:
    if profile not in SUPPORTED_PROFILES:
        raise ValueError(f"Unsupported graph profile: {profile}")

    filtered = graph.clone()

    if profile == "autonomous":
        filtered.edges = []
        filtered.invalidate_index()
    elif profile == "direct":
        filtered.keep_only_direct_edges()
    elif profile == "systems":
        filtered.filter_by_layers({"system", "component", "service", "sdr", "adr", "bdr"})
        type_by_id = {n.id: (n.record_type or "").upper() for n in filtered.nodes}
        filtered.edges = [
            e
            for e in filtered.edges
            if type_by_id.get(e.source) != "TDR" and type_by_id.get(e.target) != "TDR"
        ]
        filtered.invalidate_index()
    elif profile == "end-to-end":
        filtered.keep_full_lineage_edges()

    allowed_types = {t.upper() for t in record_types} if record_types else None
    if profile in PROFILE_RECORD_TYPES and allowed_types is None:
        allowed_types = PROFILE_RECORD_TYPES[profile]

    allowed_statuses = {s.strip().lower() for s in statuses} if statuses else None

    if allowed_types or allowed_statuses or scope:
        kept_nodes: list[GraphNode] = []
        for node in filtered.nodes:
            ntype = (node.record_type or "").upper()
            nstatus = (node.status or "").strip().lower()
            if allowed_types and ntype not in allowed_types:
                continue
            if allowed_statuses and nstatus not in allowed_statuses:
                continue
            if scope and not _node_matches_scope(node, scope):
                continue
            kept_nodes.append(node)
        filtered.nodes = kept_nodes
        filtered.invalidate_index()
        filtered._prune_edges_to_existing_nodes()

    return filtered


def render_graph(graph: TraceabilityGraph, output_format: str, profile: str) -> str:
    if output_format == "json":
        payload: dict[str, Any] = {
            "profile": profile,
            "summary": {"nodes_count": len(graph.nodes), "edges_count": len(graph.edges)},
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
        lines = [f"%% profile: {profile}", "flowchart LR"]
        used_ids: dict[str, str] = {}
        node_to_mermaid: dict[str, str] = {}
        for node in graph.nodes:
            mid = _mermaid_node_id(node.id, used_ids)
            node_to_mermaid[node.id] = mid
            lines.append(f'  {mid}["{node.id} ({node.record_type})"]')
        for edge in graph.edges:
            src_id = node_to_mermaid.get(edge.source) or _mermaid_node_id(edge.source, used_ids)
            dst_id = node_to_mermaid.get(edge.target) or _mermaid_node_id(edge.target, used_ids)
            rel_label = f"|{edge.relation_type}|" if edge.relation_type else ""
            lines.append(f"  {src_id} -->{rel_label} {dst_id}")
        return "\n".join(lines) + "\n"

    raise ValueError(f"Unsupported output format: {output_format}")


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
        description="Build and export a BtDR-PRO traceability graph for a target profile."
    )
    parser.add_argument("--records-dir", type=Path, required=True, help="Directory with BtDR records")
    parser.add_argument("--profile", choices=SUPPORTED_PROFILES, default="all")
    parser.add_argument("--format", dest="output_format", choices=SUPPORTED_FORMATS, default="json")
    parser.add_argument("--types", type=str, default=None)
    parser.add_argument("--statuses", type=str, default=None)
    parser.add_argument("--scope", type=str, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--allow-unsigned", action="store_true", help="Allow unsigned license in dev/test")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("traceability", require_signature=not args.allow_unsigned)
        records = load_btdr_records(args.records_dir)
        base_graph = build_graph_from_records(records)
        filtered = filter_graph_for_profile(
            graph=base_graph,
            profile=args.profile,
            record_types=parse_csv_set(args.types),
            statuses=parse_csv_set(args.statuses),
            scope=args.scope,
        )
        write_output(render_graph(filtered, args.output_format, args.profile), args.output)
    except (FileNotFoundError, NotADirectoryError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
