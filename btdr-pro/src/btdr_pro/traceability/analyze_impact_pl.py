#!/usr/bin/env python3
"""Analizuje wpływ zmiany, zastąpienia lub wycofania rekordów zgodnie ze specyfikacją BtDR."""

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
    # Zachowujemy krawędzie z grafu oraz uwzględniamy relacje z metadanych,
    # gdzie rekord potomny/weryfikujący wskazuje rekord źródłowy (implements_* / validates_*).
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
    # Wyznaczamy kaskadę wpływu w dół od rekordów źródłowych, identyfikując elementy
    # wymagające przeglądu, decyzji cyklu życia oraz przerwane łańcuchy powiązań.
    if change_mode not in SUPPORTED_CHANGE_MODES:
        raise ValueError(f"Nieobsługiwany tryb zmiany: {change_mode}")

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    missing_targets = [tid for tid in target_ids if tid not in node_map]
    if missing_targets:
        raise KeyError(f"Nie znaleziono rekordów w grafie: {', '.join(missing_targets)}")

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
            "# Raport analizy wpływu (BtDR-PRO)",
            "",
            f"- **Rekordy źródłowe:** `{targets_str}`",
            f"- **Tryb zmiany:** `{report['change_mode']}`",
            f"- **Liczba rekordów pod wpływem:** {summary['impacted_count']}",
            f"- **Wysokie ryzyko (wymaga decyzji):** {summary['high_risk_count']}",
            f"- **Przerwane łańcuchy:** {summary['broken_chains_count']}",
            "",
            "## Rekordy wymagające przeglądu",
        ]
        if not report["impacted_records"]:
            lines.append("Brak rekordów zależnych na zadanym zakresie.")
        else:
            lines.append("| Rekord | Typ | Status | Głębokość | Ryzyko | Powiązanie |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for item in report["impacted_records"]:
                lines.append(
                    f"| `{item['id']}` | {item['record_type']} | {item['status'] or '-'} | "
                    f"{item['depth']} | **{item['risk']}** | `{item['caused_by']}` --({item['relation']})--> |"
                )

        if report["broken_chains"]:
            lines.extend(["", "## Przerwane łańcuchy powiązań"])
            for chain in report["broken_chains"]:
                lines.append(
                    f"- `{chain['from']}` --({chain['relation']})--> `{chain['to']}` (głębokość {chain['depth']})"
                )

        return "\n".join(lines) + "\n"

    if output_format == "text":
        lines = [
            f"Rekordy źródłowe: {targets_str} (tryb: {report['change_mode']})",
            (
                f"Pod wpływem: {summary['impacted_count']} | "
                f"Wysokie ryzyko: {summary['high_risk_count']} | "
                f"Przerwane łańcuchy: {summary['broken_chains_count']}"
            ),
            "",
            "Elementy do przeglądu:",
        ]
        for item in report["impacted_records"]:
            lines.append(
                f"  - [{item['risk'].upper()}] {item['id']} ({item['record_type']}, "
                f"głębokość={item['depth']}, przez={item['caused_by']} [{item['relation']}])"
            )
        if report["broken_chains"]:
            lines.append("")
            lines.append("Przerwane łańcuchy:")
            for chain in report["broken_chains"]:
                lines.append(
                    f"  - {chain['from']} --({chain['relation']})--> {chain['to']} (brak węzła docelowego)"
                )
        return "\n".join(lines) + "\n"

    raise ValueError(f"Nieobsługiwany format raportu: {output_format}")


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
        description="Analizuje wpływ zmiany, zastąpienia lub wycofania rekordów BtDR-PRO."
    )
    parser.add_argument("--records-dir", type=Path, required=True, help="Ścieżka do katalogu z rekordami BtDR")
    parser.add_argument(
        "--record-id",
        dest="record_ids",
        type=str,
        action="append",
        required=True,
        help="Identyfikator rekordu (wielokrotnie lub po przecinku)",
    )
    parser.add_argument(
        "--mode",
        dest="change_mode",
        choices=SUPPORTED_CHANGE_MODES,
        default="modify",
        help="Scenariusz zmiany: modify, supersede lub deprecate",
    )
    parser.add_argument("--max-depth", type=int, default=None, help="Maksymalna głębokość kaskady wpływu")
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Format raportu: text, json lub markdown",
    )
    parser.add_argument("--output", type=Path, default=None, help="Opcjonalny plik wyjściowy (domyślnie stdout)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if args.max_depth is not None and args.max_depth < 0:
            raise ValueError("--max-depth nie może być liczbą ujemną.")
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Katalog rekordów nie istnieje: {args.records_dir}")

        target_ids = parse_target_ids(args.record_ids)
        if not target_ids:
            raise ValueError("Podaj co najmniej jeden poprawny --record-id.")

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
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
