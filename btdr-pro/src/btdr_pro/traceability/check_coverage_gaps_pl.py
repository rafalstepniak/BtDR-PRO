#!/usr/bin/env python3
"""Wykrywa luki w pokryciu relacji (coverage gaps) w grafie śledzenia BtDR-PRO."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Korzystamy ze wspólnego grafu z core, aby sprawdzać pokrycie na tych samych
# węzłach i krawędziach, które budują pozostałe narzędzia pakietu traceability.
from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

SUPPORTED_FORMATS = ("text", "json", "markdown")


def _outgoing_targets_by_type(
    record_id: str,
    outgoing: dict[str, list[GraphEdge]],
    node_map: dict[str, GraphNode],
) -> set[str]:
    # Zwracamy zbiór typów węzłów docelowych, na które wskazują krawędzie wychodzące z record_id.
    targets: set[str] = set()
    for edge in outgoing.get(record_id, []):
        target_node = node_map.get(edge.target)
        if target_node and target_node.record_type:
            targets.add(target_node.record_type.upper())
    return targets


def _has_successor_edge(record_id: str, outgoing: dict[str, list[GraphEdge]]) -> bool:
    # Sprawdzamy, czy rekord ma krawędź wskazującą następcę (np. superseded_by / replaced_by / supersedes).
    successor_relations = {"superseded_by", "replaced_by", "supersedes"}
    for edge in outgoing.get(record_id, []):
        rel = (edge.relation_type or "").lower()
        if rel in successor_relations or "supersed" in rel or "replac" in rel:
            return True
    return False


def detect_coverage_gaps(
    graph: TraceabilityGraph,
    require_bdr_targets: set[str] | None = None,
    require_adr_targets: set[str] | None = None,
) -> dict[str, Any]:
    # Reguły luk są parametryzowalne, aby dopasować audyt do różnych profili projektu
    # (np. pełna kaskada BDR -> SDR/ADR -> TDR lub lżejsze wdrożenia bez osobnych TDR).
    bdr_expected = {t.upper() for t in (require_bdr_targets or {"SDR", "ADR"})}
    adr_expected = {t.upper() for t in (require_adr_targets or {"TDR"})}

    node_map: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    outgoing: dict[str, list[GraphEdge]] = {}
    for edge in graph.edges:
        outgoing.setdefault(edge.source, []).append(edge)

    gaps: list[dict[str, Any]] = []

    for node in graph.nodes:
        rtype = (node.record_type or "").upper()
        status = (node.status or "").lower()
        outgoing_types = _outgoing_targets_by_type(node.id, outgoing, node_map)

        # Ignorujemy rekordy już wycofane przy sprawdzaniu wymaganego pokrycia w przód,
        # ale nadal pilnujemy, aby rekordy superseded/deprecated miały wskazany następca.
        is_retired = status in ("superseded", "deprecated", "retired")

        if rtype == "BDR" and not is_retired:
            missing_types = sorted(bdr_expected - outgoing_types)
            if missing_types:
                gaps.append(
                    {
                        "record_id": node.id,
                        "record_type": rtype,
                        "status": node.status,
                        "rule": "bdr_missing_downstream_coverage",
                        "severity": "error",
                        "missing_target_types": missing_types,
                        "message": f"BDR {node.id} nie ma powiązań do wymaganych typów: {', '.join(missing_types)}",
                    }
                )

        if rtype == "ADR" and not is_retired:
            missing_types = sorted(adr_expected - outgoing_types)
            if missing_types:
                gaps.append(
                    {
                        "record_id": node.id,
                        "record_type": rtype,
                        "status": node.status,
                        "rule": "adr_missing_downstream_coverage",
                        "severity": "warning",
                        "missing_target_types": missing_types,
                        "message": f"ADR {node.id} nie ma powiązań do wymaganych typów: {', '.join(missing_types)}",
                    }
                )

        if status in ("superseded", "deprecated") and not _has_successor_edge(node.id, outgoing):
            gaps.append(
                {
                    "record_id": node.id,
                    "record_type": rtype,
                    "status": node.status,
                    "rule": "retired_record_missing_successor",
                    "severity": "error",
                    "missing_target_types": [],
                    "message": f"Rekord {node.id} ma status '{node.status}', ale brak relacji wskazującej następcę.",
                }
            )

    gaps.sort(key=lambda item: (0 if item["severity"] == "error" else 1, item["record_id"], item["rule"]))
    errors_count = sum(1 for g in gaps if g["severity"] == "error")
    warnings_count = sum(1 for g in gaps if g["severity"] == "warning")

    return {
        "summary": {
            "total_records": len(graph.nodes),
            "gaps_count": len(gaps),
            "errors_count": errors_count,
            "warnings_count": warnings_count,
        },
        "gaps": gaps,
    }


def format_report(report: dict[str, Any], output_format: str) -> str:
    if output_format == "json":
        return json.dumps(report, indent=2, ensure_ascii=False) + "\n"

    summary = report["summary"]
    if output_format == "markdown":
        lines = [
            "# Raport luk w pokryciu relacji (BtDR-PRO)",
            "",
            f"- **Przeanalizowane rekordy:** {summary['total_records']}",
            f"- **Łączna liczba luk:** {summary['gaps_count']}",
            f"- **Błędy (error):** {summary['errors_count']}",
            f"- **Ostrzeżenia (warning):** {summary['warnings_count']}",
            "",
        ]
        if not report["gaps"]:
            lines.append("Nie wykryto żadnych luk w pokryciu relacji.")
        else:
            lines.append("| Rekord | Typ | Reguła | Ważność | Szczegóły |")
            lines.append("| --- | --- | --- | --- | --- |")
            for gap in report["gaps"]:
                lines.append(
                    f"| `{gap['record_id']}` | {gap['record_type'] or '-'} | `{gap['rule']}` | "
                    f"**{gap['severity']}** | {gap['message']} |"
                )
        return "\n".join(lines) + "\n"

    if output_format == "text":
        lines = [
            (
                f"Rekordy: {summary['total_records']} | Luki: {summary['gaps_count']} "
                f"(błędy: {summary['errors_count']}, ostrzeżenia: {summary['warnings_count']})"
            )
        ]
        for gap in report["gaps"]:
            lines.append(f"  - [{gap['severity'].upper()}] {gap['record_id']} ({gap['rule']}): {gap['message']}")
        return "\n".join(lines) + "\n"

    raise ValueError(f"Nieobsługiwany format raportu: {output_format}")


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
        description="Sprawdza luki w pokryciu powiązań (BDR, ADR, superseded/deprecated) w BtDR-PRO."
    )
    parser.add_argument(
        "--records-dir",
        type=Path,
        required=True,
        help="Ścieżka do katalogu z rekordami BtDR",
    )
    parser.add_argument(
        "--bdr-targets",
        type=str,
        default="SDR,ADR",
        help="Wymagane typy rekordów docelowych dla BDR (domyślnie: SDR,ADR)",
    )
    parser.add_argument(
        "--adr-targets",
        type=str,
        default="TDR",
        help="Wymagane typy rekordów docelowych dla ADR (domyślnie: TDR)",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=SUPPORTED_FORMATS,
        default="text",
        help="Format raportu: text, json lub markdown",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Opcjonalny plik wyjściowy (domyślnie stdout)",
    )
    parser.add_argument(
        "--fail-on-gaps",
        action="store_true",
        help="Zwraca kod wyjścia 1, jeśli wykryto jakiekolwiek luki",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if not args.records_dir.exists():
            raise FileNotFoundError(f"Katalog rekordów nie istnieje: {args.records_dir}")

        records = load_btdr_records(args.records_dir)
        graph = build_graph_from_records(records)
        report = detect_coverage_gaps(
            graph=graph,
            require_bdr_targets=parse_csv_set(args.bdr_targets),
            require_adr_targets=parse_csv_set(args.adr_targets),
        )
        rendered = format_report(report=report, output_format=args.output_format)
        write_output(rendered, args.output)

        # W trybie CI/CD --fail-on-gaps pozwala zatrzymać pipeline przy brakach w pokryciu.
        if args.fail_on_gaps and report["summary"]["gaps_count"] > 0:
            return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
