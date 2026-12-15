#!/usr/bin/env python3
"""Analizuje ścieżkę zastąpień (supersedes / superseded_by) dla wskazanego rekordu BtDR."""

from __future__ import annotations

import argparse
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass
class LineageRecord:
    record_id: str
    rec_type: str
    title: str
    status: str
    supersedes: list[str]
    superseded_by: list[str]


def extract_frontmatter(file_path: Path) -> dict[str, Any] | None:
    text = file_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "---":
        return None

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            end_idx = idx
            break

    if end_idx is None:
        return None

    yaml_raw = "\n".join(lines[1:end_idx])
    try:
        data = yaml.safe_load(yaml_raw)
    except yaml.YAMLError:
        return None

    return data if isinstance(data, dict) else None


def normalize_id_list(val: Any) -> list[str]:
    if isinstance(val, str):
        cleaned = val.strip()
        return [cleaned] if cleaned else []
    if isinstance(val, list):
        result: list[str] = []
        for item in val:
            if isinstance(item, str) and item.strip():
                result.append(item.strip())
        return list(dict.fromkeys(result))
    return []


def collect_files(paths: list[str], exclude_patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_file() and p.suffix.lower() == ".md":
            found.append(p)
        elif p.is_dir():
            found.extend(sorted(p.rglob("*.md")))

    filtered: list[Path] = []
    for f in found:
        f_posix = f.as_posix()
        if any(pat in f_posix or pat in f.name for pat in exclude_patterns):
            continue
        filtered.append(f)

    return list(dict.fromkeys(filtered))


def load_lineage_records(files: list[Path]) -> dict[str, LineageRecord]:
    raw_items: dict[str, tuple[str, str, str, list[str], list[str]]] = {}

    for path in files:
        fm = extract_frontmatter(path)
        if not fm:
            continue

        rec_id = str(fm.get("id") or "").strip()
        rec_type = str(fm.get("type") or "").strip().upper()
        title = str(fm.get("title") or "").strip()
        status = str(fm.get("status") or "Unknown").strip()

        if not rec_id or not title:
            continue

        sup_list = normalize_id_list(fm.get("supersedes"))
        sup_by_list = normalize_id_list(fm.get("superseded_by"))
        raw_items[rec_id] = (rec_type, title, status, sup_list, sup_by_list)

    records: dict[str, LineageRecord] = {}
    for rec_id, (rec_type, title, status, sup_list, sup_by_list) in raw_items.items():
        records[rec_id] = LineageRecord(
            record_id=rec_id,
            rec_type=rec_type,
            title=title,
            status=status,
            supersedes=list(sup_list),
            superseded_by=list(sup_by_list),
        )

    for rec_id, node in records.items():
        for old_id in node.supersedes:
            if old_id in records and rec_id not in records[old_id].superseded_by:
                records[old_id].superseded_by.append(rec_id)
        for new_id in node.superseded_by:
            if new_id in records and rec_id not in records[new_id].supersedes:
                records[new_id].supersedes.append(rec_id)

    return records


def trace_ancestors(
    records: dict[str, LineageRecord], target_id: str
) -> tuple[dict[str, int], list[tuple[str, str]]]:
    distances: dict[str, int] = {target_id: 0}
    edges_set: set[tuple[str, str]] = set()
    queue: deque[tuple[str, int]] = deque([(target_id, 0)])

    while queue:
        current_id, dist = queue.popleft()
        current = records.get(current_id)
        if not current:
            continue

        for prev_id in current.supersedes:
            edges_set.add((prev_id, current_id))
            if prev_id not in distances:
                distances[prev_id] = dist + 1
                queue.append((prev_id, dist + 1))

    return distances, sorted(edges_set)


def trace_descendants(
    records: dict[str, LineageRecord], target_id: str
) -> list[tuple[str, str]]:
    visited: set[str] = {target_id}
    edges_set: set[tuple[str, str]] = set()
    queue: deque[str] = deque([target_id])

    while queue:
        current_id = queue.popleft()
        current = records.get(current_id)
        if not current:
            continue

        for next_id in current.superseded_by:
            edges_set.add((current_id, next_id))
            if next_id not in visited:
                visited.add(next_id)
                queue.append(next_id)

    return sorted(edges_set)


def format_node_label(records: dict[str, LineageRecord], rec_id: str) -> str:
    node = records.get(rec_id)
    if not node:
        return f"{rec_id} [brak rekordu w rejestrze]"
    return f"{node.record_id}: {node.title} ({node.status})"


def print_summary(
    records: dict[str, LineageRecord],
    target_id: str,
    distances: dict[str, int],
    ancestor_edges: list[tuple[str, str]],
    descendant_edges: list[tuple[str, str]],
) -> None:
    target = records[target_id]
    ancestors = [
        (rec_id, step) for rec_id, step in distances.items() if rec_id != target_id
    ]
    ancestors.sort(key=lambda item: (item[1], item[0]))

    print(f"Rekord docelowy: {format_node_label(records, target_id)}")
    print(f"Status bieżący: {target.status}")
    print(f"Liczba wcześniejszych rekordów w łańcuchu supersedes: {len(ancestors)}")

    if not ancestors:
        print("Ścieżka wcześniejszych zastąpień: brak (rekord nie wskazuje wcześniejszych rekordów w supersedes).")
    else:
        print("\nŚcieżka dojścia (od najbliższych poprzedników w głąb historii):")
        for rec_id, step in ancestors:
            print(f"  - krok -{step}: {format_node_label(records, rec_id)}")

        print("\nKolejność nadpisywania (starszy -> nowszy):")
        for src_id, dst_id in ancestor_edges:
            print(f"  {src_id} --(supersedes)--> {dst_id}")

    if descendant_edges:
        print("\nUwaga — rekord ma również późniejsze zastąpienia (superseded_by):")
        for src_id, dst_id in descendant_edges:
            print(f"  {src_id} --(superseded_by)--> {dst_id}")


def sanitize_mermaid_id(rec_id: str) -> str:
    return rec_id.replace("-", "_")


def escape_label(text: str) -> str:
    return text.replace('"', "'").strip()


def build_mermaid(
    records: dict[str, LineageRecord],
    target_id: str,
    ancestor_edges: list[tuple[str, str]],
    descendant_edges: list[tuple[str, str]],
    include_descendants: bool = False,
) -> str:
    involved_ids: set[str] = {target_id}
    all_edges: list[tuple[str, str, str]] = []

    for src, dst in ancestor_edges:
        involved_ids.add(src)
        involved_ids.add(dst)
        all_edges.append((src, dst, "supersedes"))

    if include_descendants:
        for src, dst in descendant_edges:
            involved_ids.add(src)
            involved_ids.add(dst)
            all_edges.append((src, dst, "superseded by"))

    lines: list[str] = ["```mermaid", "flowchart LR"]

    for rec_id in sorted(involved_ids):
        m_id = sanitize_mermaid_id(rec_id)
        if rec_id in records:
            node = records[rec_id]
            label = f"{node.record_id}: {escape_label(node.title)} ({node.status})"
        else:
            label = f"{rec_id} (brak rekordu)"
        lines.append(f'  {m_id}["{label}"]')

    for src, dst, edge_label in list(dict.fromkeys(all_edges)):
        src_m = sanitize_mermaid_id(src)
        dst_m = sanitize_mermaid_id(dst)
        lines.append(f'  {src_m} -. "{edge_label}" .-> {dst_m}')

    target_m = sanitize_mermaid_id(target_id)
    lines.append(f"  style {target_m} stroke-width:3px")
    lines.append("```")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Śledzi historię zastąpień (supersedes / superseded_by) dla wskazanego rekordu BtDR."
    )
    parser.add_argument("record_id", help="Identyfikator rekordu docelowego, np. BDR-0010.")
    parser.add_argument(
        "paths",
        nargs="+",
        help="Ścieżki do plików Markdown rekordów lub katalogów.",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=["template", "XXXX", "README.md", "INDEX.md"],
        help="Fragmenty ścieżek lub nazw plików do wykluczenia.",
    )
    parser.add_argument(
        "--mermaid",
        action="store_true",
        help="Wypisuje diagram Mermaid na stdout (lub zapisuje do -o).",
    )
    parser.add_argument(
        "--include-descendants",
        action="store_true",
        help="Dołącza także późniejsze zastąpienia (superseded_by), jeśli rekord został później nadpisany.",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Opcjonalna ścieżka do zapisania diagramu Mermaid w pliku .md.",
    )

    args = parser.parse_args()
    files = collect_files(args.paths, args.exclude)
    if not files:
        print("Nie znaleziono plików Markdown rekordów.", file=sys.stderr)
        return 1

    records = load_lineage_records(files)
    target_id = args.record_id.strip()
    if target_id not in records:
        print(f"Nie znaleziono rekordu '{target_id}'.", file=sys.stderr)
        return 1

    distances, ancestor_edges = trace_ancestors(records, target_id)
    descendant_edges = trace_descendants(records, target_id)

    diagram = build_mermaid(
        records=records,
        target_id=target_id,
        ancestor_edges=ancestor_edges,
        descendant_edges=descendant_edges,
        include_descendants=args.include_descendants,
    )

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(diagram + "\n", encoding="utf-8")
        print_summary(records, target_id, distances, ancestor_edges, descendant_edges)
        print(f"\nZapisano diagram Mermaid do: {out_path}")
    elif args.mermaid:
        print(diagram)
    else:
        print_summary(records, target_id, distances, ancestor_edges, descendant_edges)

    return 0


if __name__ == "__main__":
    sys.exit(main())
