#!/usr/bin/env python3
"""Generate a Markdown index of BtDR Framework decision records (BDR, SDR, ADR, TDR)."""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

TYPE_ORDER = ("bdr", "sdr", "adr", "tdr")
TYPE_LABELS = {
    "bdr": "BDR — Business Decision Records",
    "sdr": "SDR — System Decision Records",
    "adr": "ADR — Architecture Decision Records",
    "tdr": "TDR — Test Decision Records",
}
OUTGOING_LINK_FIELDS = (
    ("implements_bdr", "implements", "-->"),
    ("implements_sdr", "implements", "-->"),
    ("validates_adr", "validates", "-->"),
    ("validates_sdr", "validates", "-->"),
    ("validates_bdr", "validates", "-->"),
)


@dataclass
class RecordSummary:
    record_id: str
    rec_type: str
    title: str
    status: str
    date_str: str
    effective_from: str
    owners: list[str]
    tags: list[str]
    links: list[str]
    outgoing_edges: list[tuple[str, str, str]]  # (target_id, label, arrow)
    supersedes: str | None
    superseded_by: str | None
    file_path: Path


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


def format_date_val(val: Any) -> str:
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, str):
        return val.strip()
    return ""


def load_records(files: list[Path]) -> list[RecordSummary]:
    records: list[RecordSummary] = []

    for path in files:
        fm = extract_frontmatter(path)
        if not fm:
            continue

        rec_id = str(fm.get("id") or "").strip()
        rec_type = str(fm.get("type") or "").strip().lower()
        title = str(fm.get("title") or "").strip()
        status = str(fm.get("status") or "Unknown").strip()

        if not rec_id or rec_type not in TYPE_LABELS or not title:
            continue

        links: list[str] = []
        outgoing_edges: list[tuple[str, str, str]] = []
        for field_name, label, arrow in OUTGOING_LINK_FIELDS:
            for target_id in to_str_list(fm.get(field_name)):
                links.append(target_id)
                outgoing_edges.append((target_id, label, arrow))

        supersedes_raw = fm.get("supersedes")
        supersedes = (
            str(supersedes_raw).strip()
            if isinstance(supersedes_raw, str) and supersedes_raw.strip()
            else None
        )
        if supersedes:
            outgoing_edges.append((supersedes, "supersedes", "-.->"))

        superseded_by_raw = fm.get("superseded_by")
        superseded_by = (
            str(superseded_by_raw).strip()
            if isinstance(superseded_by_raw, str) and superseded_by_raw.strip()
            else None
        )

        records.append(
            RecordSummary(
                record_id=rec_id,
                rec_type=rec_type,
                title=title,
                status=status,
                date_str=format_date_val(fm.get("date")),
                effective_from=format_date_val(fm.get("effective_from")),
                owners=to_str_list(fm.get("owners")),
                tags=to_str_list(fm.get("tags")),
                links=list(dict.fromkeys(links)),
                outgoing_edges=list(dict.fromkeys(outgoing_edges)),
                supersedes=supersedes,
                superseded_by=superseded_by,
                file_path=path,
            )
        )

    records.sort(key=lambda r: (TYPE_ORDER.index(r.rec_type), r.record_id))
    return records


def relative_link(target_file: Path, from_file: Path) -> str:
    target_abs = target_file.resolve()
    from_dir_abs = from_file.resolve().parent
    rel = os.path.relpath(target_abs, start=from_dir_abs)
    return Path(rel).as_posix()


def escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def sanitize_mermaid_id(rec_id: str) -> str:
    return rec_id.replace("-", "_")


def escape_mermaid_label(text: str) -> str:
    return text.replace('"', "'").strip()


def has_direct_relations(records_by_id: dict[str, RecordSummary], center_id: str) -> bool:
    center = records_by_id[center_id]
    if center.outgoing_edges or center.superseded_by:
        return True
    for other_id, other in records_by_id.items():
        if other_id == center_id:
            continue
        if any(dst == center_id for dst, _, _ in other.outgoing_edges):
            return True
        if other.superseded_by == center_id:
            return True
    return False


def build_record_mermaid(records_by_id: dict[str, RecordSummary], center_id: str) -> str:
    center = records_by_id[center_id]
    involved_ids: set[str] = {center_id}
    edges: list[tuple[str, str, str, str]] = []

    for target_id, label, arrow in center.outgoing_edges:
        involved_ids.add(target_id)
        edges.append((center_id, target_id, label, arrow))

    if center.superseded_by:
        involved_ids.add(center.superseded_by)
        edges.append((center.superseded_by, center_id, "supersedes", "-.->"))

    for other_id, other in records_by_id.items():
        if other_id == center_id:
            continue
        for target_id, label, arrow in other.outgoing_edges:
            if target_id == center_id:
                involved_ids.add(other_id)
                edges.append((other_id, center_id, label, arrow))
        if other.superseded_by == center_id:
            involved_ids.add(other_id)
            edges.append((center_id, other_id, "supersedes", "-.->"))

    unique_edges = list(dict.fromkeys(edges))
    lines: list[str] = ["```mermaid", "flowchart LR"]

    for rec_id in sorted(involved_ids):
        node_m = sanitize_mermaid_id(rec_id)
        if rec_id in records_by_id:
            node = records_by_id[rec_id]
            title_clean = escape_mermaid_label(node.title)
            label_text = f"{node.record_id}: {title_clean} ({node.status})"
        else:
            label_text = f"{rec_id} (missing record)"
        lines.append(f'  {node_m}["{label_text}"]')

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


def resolve_graphs_dir(output_file: Path, graphs_dir_arg: str | None) -> Path:
    if graphs_dir_arg:
        p = Path(graphs_dir_arg)
        if not p.is_absolute():
            return output_file.parent / p
        return p
    return output_file.parent / "graphs"


def generate_record_graphs(
    records: list[RecordSummary],
    output_file: Path,
    graphs_dir_arg: str | None,
    graphs_mode: str,
    clean_graphs: bool,
) -> tuple[Path, dict[str, Path]]:
    graphs_dir = resolve_graphs_dir(output_file, graphs_dir_arg)
    graphs_dir.mkdir(parents=True, exist_ok=True)

    records_by_id = {r.record_id: r for r in records}
    generated_files: dict[str, Path] = {}
    expected_filenames: set[str] = set()

    for rec in records:
        should_generate = graphs_mode == "all" or has_direct_relations(records_by_id, rec.record_id)
        if not should_generate:
            continue

        diagram = build_record_mermaid(records_by_id, rec.record_id)
        graph_file = graphs_dir / f"{rec.record_id}.md"
        graph_file.write_text(diagram + "\n", encoding="utf-8")
        generated_files[rec.record_id] = graph_file
        expected_filenames.add(graph_file.name)

    if clean_graphs:
        for existing in graphs_dir.glob("*.md"):
            if existing.name not in expected_filenames:
                existing.unlink()

    return graphs_dir, generated_files


def render_markdown(
    records: list[RecordSummary],
    output_file: Path,
    graph_paths: dict[str, Path] | None = None,
) -> str:
    graph_paths = graph_paths or {}
    lines: list[str] = [
        "# BtDR Record Index",
        "",
        "Generated automatically from YAML frontmatter of decision records.",
        "",
        "## Summary by Type and Status",
        "",
    ]

    type_counts = Counter(r.rec_type for r in records)
    status_counts = Counter(r.status for r in records)

    lines.append(
        "- **Total records:** "
        f"**{len(records)}** "
        f"(BDR: {type_counts['bdr']}, SDR: {type_counts['sdr']}, "
        f"ADR: {type_counts['adr']}, TDR: {type_counts['tdr']})"
    )
    if status_counts:
        status_summary = ", ".join(f"{k}: {v}" for k, v in sorted(status_counts.items()))
        lines.append(f"- **Statuses:** {status_summary}")
    lines.append("")

    for rec_type in TYPE_ORDER:
        group = [r for r in records if r.rec_type == rec_type]
        lines.append(f"## {TYPE_LABELS[rec_type]}")
        lines.append("")

        if not group:
            lines.append("_No records of this type._")
            lines.append("")
            continue

        lines.append("| ID | Title | Status | Date | Effective From | Links | Owners |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")

        for rec in group:
            link_path = relative_link(rec.file_path, output_file)
            title_cell = f"[{escape_cell(rec.title)}]({link_path})"
            status_cell = escape_cell(rec.status)
            if rec.status == "Superseded" and rec.superseded_by:
                status_cell += f" (→ {escape_cell(rec.superseded_by)})"

            base_links = ", ".join(f"`{escape_cell(x)}`" for x in rec.links) if rec.links else ""
            if rec.links and rec.record_id in graph_paths:
                g_rel = relative_link(graph_paths[rec.record_id], output_file)
                links_cell = f"{base_links} · [graph]({g_rel})"
            else:
                links_cell = base_links

            owners_cell = ", ".join(escape_cell(o) for o in rec.owners) if rec.owners else "—"
            eff_cell = f"`{escape_cell(rec.effective_from)}`" if rec.effective_from else "—"
            date_cell = f"`{escape_cell(rec.date_str)}`" if rec.date_str else "—"

            lines.append(
                f"| `{escape_cell(rec.record_id)}` | {title_cell} | {status_cell} | "
                f"{date_cell} | {eff_cell} | {links_cell} | {owners_cell} |"
            )

        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def collect_markdown_files(
    paths: list[str],
    exclude_patterns: list[str],
    output_file: Path,
    graphs_dir: Path | None = None,
) -> list[Path]:
    found: list[Path] = []
    out_resolved = output_file.resolve()
    graphs_resolved = graphs_dir.resolve() if graphs_dir else None

    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_file() and p.suffix.lower() == ".md":
            found.append(p)
        elif p.is_dir():
            found.extend(sorted(p.rglob("*.md")))

    result: list[Path] = []
    for f in found:
        f_res = f.resolve()
        if f_res == out_resolved:
            continue
        if graphs_resolved and (f_res == graphs_resolved or graphs_resolved in f_res.parents):
            continue
        f_posix = f.as_posix()
        if any(pat in f_posix or pat in f.name for pat in exclude_patterns):
            continue
        result.append(f)

    return list(dict.fromkeys(result))


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a BtDR record index in Markdown.")
    parser.add_argument(
        "paths",
        nargs="+",
        help="Paths to files or directories containing Markdown records.",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="docs/decisions/INDEX.md",
        help="Output index file path (default: docs/decisions/INDEX.md).",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=["template", "XXXX", "README.md", "INDEX.md"],
        help="Path or filename substrings to exclude.",
    )
    parser.add_argument(
        "--with-graphs",
        action="store_true",
        help="Generate and overwrite local Mermaid graph files and add [graph] links for records with outgoing references.",
    )
    parser.add_argument(
        "--graphs-dir",
        default=None,
        help="Directory for Mermaid graph files (default: 'graphs' subdirectory next to the output index file).",
    )
    parser.add_argument(
        "--graphs-mode",
        choices=("linked", "all"),
        default="linked",
        help="Graph generation mode: 'linked' (linked records only, default) or 'all' (all records).",
    )
    parser.add_argument(
        "--clean-graphs",
        action="store_true",
        help="Remove .md files in the graphs directory that no longer match the current record set.",
    )

    args = parser.parse_args()
    output_path = Path(args.output)
    graphs_dir_preview = resolve_graphs_dir(output_path, args.graphs_dir) if args.with_graphs else None
    files = collect_markdown_files(args.paths, args.exclude, output_path, graphs_dir=graphs_dir_preview)

    if not files:
        print("No Markdown record files found.", file=sys.stderr)
        return 1

    records = load_records(files)
    graph_paths: dict[str, Path] = {}
    graphs_dir: Path | None = None

    if args.with_graphs:
        graphs_dir, graph_paths = generate_record_graphs(
            records=records,
            output_file=output_path,
            graphs_dir_arg=args.graphs
