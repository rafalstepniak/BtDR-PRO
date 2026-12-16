#!/usr/bin/env python3
"""Buduje i eksportuje graf śledzenia powiązań (traceability) dla rekordów BtDR-PRO."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Korzystamy ze wspólnego rdzenia core, aby nie duplikować parsowania rekordów
# ani podstawowej konstrukcji węzłów i krawędzi grafu w innych modułach PRO.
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
    # Profil steruje tym, jakie warstwy relacji i węzłów są istotne w danym widoku:
    # - direct: bezpośrednie relacje między rekordami (np. powiązania sąsiednie / bezpośrednie)
    # - systems: relacje w obrębie poziomów systemowych i komponentowych
    # - end-to-end: pełna ścieżka od wymagań/decyzji biznesowych aż po implementację/testy
    # - all: pełny graf bez zawężania profilu
    filtered = graph.clone()

    if profile == "direct":
        filtered.keep_only_direct_edges()
    elif profile == "systems":
        filtered.filter_by_layers({"system", "component", "service"})
    elif profile == "end-to-end":
        filtered.keep_full_lineage_edges()
    elif profile != "all":
        raise ValueError(f"Nieobsługiwany profil grafu: {profile}")

    # Filtry atrybutowe stosujemy po zawężeniu profilu, aby zachować spójność krawędzi
    # (krawędź może istnieć tylko między węzłami, które pozostały w grafie).
    if record_types or statuses or scope:
        filtered.filter_nodes(
            record_types=record_types,
            statuses=statuses,
            scope=scope,
        )

    return filtered


def render_graph(graph: TraceabilityGraph, output_format: str, profile: str) -> str:
    # Delegujemy formatowanie do metod grafu lub budujemy reprezentację wyjściową
    # tak, aby każdy eksporter używał tych samych metadanych węzłów i krawędzi.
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
        lines = [f'digraph btdr_traceability {{', f'  // profil: {profile}']
        for node in graph.nodes:
            label = f"{node.id}\\n[{node.record_type}]"
            lines.append(f'  "{node.id}" [label="{label}"];')
        for edge in graph.edges:
            rel_label = edge.relation_type or "relates"
            lines.append(f'  "{edge.source}" -> "{edge.target}" [label="{rel_label}"];')
        lines.append("}")
        return "\n".join(lines) + "\n"

    if output_format == "mermaid":
        # Mermaid LR dobrze czyta kaskadowe łańcuchy zależności w dokumentacji Markdown.
        lines = [f"%% profil: {profile}", "flowchart LR"]
        for node in graph.nodes:
            safe_id = node.id.replace("-", "_").replace(".", "_")
            lines.append(f'  {safe_id}["{node.id} ({node.record_type})"]')
        for edge in graph.edges:
            src_id = edge.source.replace("-", "_").replace(".", "_")
            dst_id = edge.target.replace("-", "_").replace(".", "_")
            rel_label = f"|{edge.relation_type}|" if edge.relation_type else ""
            lines.append(f"  {src_id} -->{rel_label} {dst_id}")
        return "\n".join(lines) + "\n"

    raise ValueError(f"Nieobsługiwany format wyjściowy: {output_format}")


def write_output(content: str, output_path: Path | None) -> None:
    # Brak --output oznacza wypisanie na stdout, co ułatwia łączenie skryptu w potokach CI/CD.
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
        description="Buduje i eksportuje graf powiązań rekordów BtDR-PRO dla wybranego profilu."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Ścieżka do katalogu z rekordami BtDR (Markdown/YAML)",
    )
    parser.add_argument(
        "--profile",
        choices=SUPPORTED_PROFILES,
        default="all",
        help="Profil widoku grafu: direct, systems, end-to-end lub all",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="json",
        help="Format eksportu grafu: json, dot lub mermaid",
    )
    parser.add_argument(
        "--types",
        type=str,
        default=None,
        help="Opcjonalna lista typów rekordów oddzielona przecinkami (np. BDR,ADR,TDR)",
    )
    parser.add_argument(
        "--statuses",
        type=str,
        default=None,
        help="Opcjonalna lista statusów oddzielona przecinkami (np. Accepted,Proposed)",
    )
    parser.add_argument(
        "--scope",
        type=str,
        default=None,
        help="Opcjonalny filtr zakresu / systemu / inicjatywy",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Ścieżka pliku wyjściowego (domyślnie stdout)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Katalog rekordów nie istnieje: {args.records_dir}")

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
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
