#!/usr/bin/env python3
"""Generates a local Mermaid graph for a single BtDR record and its related records."""

from __future__ import annotations

import argparse
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

OUTGOING_LINK_FIELDS = (
    ("implements_bdr", "implements", "-->"),
    ("implements_sdr", "implements", "-->"),
    ("validates_adr", "validates", "-->"),
    ("validates_sdr", "validates", "-->"),
    ("validates_bdr", "validates", "-->"),
)


@dataclass
class RecordNode:
    record_id: str
    rec_type: str
    title: str
    status: str
    outgoing: list[tuple[str, str, str]]  # (target_id, label, arrow)
    superseded_by: str | None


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


def to_str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]
    return []


def load_record_map(files: list[Path]) -> dict[str, RecordNode]:
    records: dict[str, RecordNode] = {}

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

        outgoing: list[tuple[str, str, str]] = []
        for field_name, label, arrow in OUTGOING_LINK_FIELDS:
            for target_id in to_str_list(fm.get(field_name)):
                outgoing.append((target_id, label, arrow))

        supersedes = fm.get("supersedes")
        if isinstance(supersedes, str) and supersedes.strip():
            outgoing.append((supersedes.strip(), "supersedes", "-.->"))

        superseded_by_raw = fm.get("superseded_by")
        superseded_by = (
            str(superseded_by_raw).strip()
            if isinstance(superseded_by_raw, str) and superseded_by_raw.strip()
            else None
        )

        records[rec_id] = RecordNode(
            record_id=rec_id,
            rec_type=rec_type,
            title=title,
            status=status,
            outgoing=list(dict.fromkeys(outgoing)),
            superseded_by=superseded_by,
        )

    return records


def sanitize_mermaid_id(rec_id: str) -> str:
    return rec_id.replace("-", "_")


def escape_label(text: str) -> str:
    return text.replace('"', "'").strip()


def direct_edges_for_node(
    records: dict[str, RecordNode], node_id: str
) -> list[tuple[str, str, str, str]]:
    edges: list[tuple[str, str, str, str]] = []
    node = records.get(node_id)

    if node is not None:
        for target_id, label, arrow in node.outgoing:
            edges.append((node_id, target_id, label, arrow))

        if node.superseded_by:
            edges.append((node.superseded_by, node_id, "supersedes", "-.->"))

    for other_id, other in records.items():
        if other_id == node_id:
            continue
        for target_id, label, arrow in other.outgoing:
            if target_id == node_id:
                edges.append((other_id, node_id, label, arrow))
        if other.superseded_by == node_id:
            edges.append((node_id, other_id, "supersedes", "-.->"))

    return list(dict.fromkeys(edges))


def build_record_mermaid(
    records: dict[str, RecordNode],
    center_id: str,
    max_depth: int = 1,
) -> str:
    involved_ids: set[str] = {center_id}
    visited_for_expansion: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(center_id, 0)])

    while queue:
        current_id, current_depth = queue.popleft()
        if current_depth >= max_depth or current_id in visited_for_expansion:
            continue
        visited_for_expansion.add(current_id)

        for src, dst, _, _ in direct_edges_for_node(records, current_id):
            neighbor_id = dst if src == current_id else src
            involved_ids.add(neighbor_id)
            if neighbor_id in records and neighbor_id not in visited_for_expansion:
                queue.append((neighbor_id, current_depth + 1))

    edges: list[tuple[str, str, str, str]] = []
    for node_id in sorted(involved_ids):
        for src, dst, label, arrow in direct_edges_for_node(records, node_id):
            if src in involved_ids and dst in involved_ids:
                edges.append((src, dst, label, arrow))

    unique_edges = list(dict.fromkeys(edges))

    lines: list[str] = ["```mermaid", "flowchart LR"]

    for rec_id in sorted(involved_ids):
        node_mermaid_id = sanitize_mermaid_id(rec_id)
        if rec_id in records:
            node = records[rec_id]
            short_title = escape_label(node.title)
            label_text = f"{node.record_id}: {short_title} ({node.status})"
        else:
            label_text = f"{rec_id} (missing record)"

        lines.append(f'  {node_mermaid_id}["{label_text}"]')

    for src, dst, label, arrow in unique_edges:
        src_m = sanitize_mermaid_id(src)
        dst_m = sanitize_mermaid_id(dst)
        if arrow == "-.->":
            lines.append(f'  {src_m} -. "{label}" .-> {dst_m}')
        else:
            lines.append(f'  {src_m} -- "{label}" --> {dst_m}')

    center_m = sanitize_mermaid_id(center_id)
    lines.append(f"  style {center_m} stroke-width:3px")
    lines.append("```")
    return "\n".join(lines)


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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generates a Mermaid mini-graph for a given BtDR record and its related records."
    )
    parser.add_argument("record_id", help="Record identifier, e.g. ADR-0009.")
    parser.add_argument(
        "paths",
        nargs="+",
        help="Paths to Markdown record files or directories.",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=["template", "XXXX", "README.md", "INDEX.md"],
        help="Path or filename substrings to exclude.",
    )
    parser.add_argument(
        "--graph-depth",
        type=int,
        default=1,
        help="Number of relation hops around the record (1 to 3, default: 1).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Optional path to save the Mermaid block to a .md file.",
    )

    args = parser.parse_args()
    if args.graph_depth < 1 or args.graph_depth > 3:
        print("--graph-depth must be between 1 and 3.", file=sys.stderr)
        return 1

    files = collect_files(args.paths, args.exclude)
    if not files:
        print("No Markdown record files found.", file=sys.stderr)
        return 1

    records = load_record_map(files)
    target_id = args.record_id.strip()
    if target_id not in records:
        print(f"Record '{target_id}' not found.", file=sys.stderr)
        return 1

    diagram = build_record_mermaid(records, target_id, max_depth=args.graph_depth)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(diagram + "\n", encoding="utf-8")
        print(f"Saved graph for {target_id} to: {out_path}")
    else:
        print(diagram)

    return 0


if __name__ == "__main__":
    sys.exit(main())
