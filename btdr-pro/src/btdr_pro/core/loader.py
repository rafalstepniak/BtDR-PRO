"""Markdown/YAML frontmatter loader and supersession consistency auditor for BtDR-PRO."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .graph import EVOLUTION_KEYS, GraphEdge, GraphNode, TraceabilityGraph

VALID_RECORD_TYPES: tuple[str, ...] = (
    "ADR",
    "REQ",
    "COMP",
    "SPEC",
    "TEST",
    "DEC",
    "INC",
    "POL",
)

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)
_ID_RE = re.compile(r"\b([A-Z]{2,6}-\d{1,6})\b")


@dataclass
class LoadResult:
    graph: TraceabilityGraph
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    loaded_files: list[Path] = field(default_factory=list)


def _normalize_evolution_value(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, (list, tuple, set)):
        result: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                result.append(item.strip())
        return result
    return [str(value).strip()] if str(value).strip() else []


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val or val.lower() in {"null", "none", "~"}:
        return None
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part.strip().strip("'\"")) for part in inner.split(",")]
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    return val


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text

    raw_fm = match.group(1)
    body = text[match.end() :]
    data: dict[str, Any] = {}
    current_key: str | None = None

    for line in raw_fm.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key is not None:
            item = _parse_scalar(stripped[2:])
            existing = data.get(current_key)
            if isinstance(existing, list):
                existing.append(item)
            else:
                data[current_key] = [item] if item is not None else []
            continue
        if ":" in line:
            key, rest = line.split(":", 1)
            key = key.strip()
            current_key = key
            rest = rest.strip()
            if rest:
                data[key] = _parse_scalar(rest)
            else:
                data[key] = []

    return data, body


def _infer_record_type(record_id: str, file_path: Path, raw_type: Any) -> str:
    prefix_source = record_id.upper() or file_path.stem.upper()
    for rtype in VALID_RECORD_TYPES:
        if prefix_source.startswith((f"{rtype}-", rtype)):
            return rtype
    return raw_type.strip().upper() if isinstance(raw_type, str) and raw_type.strip() else "UNKNOWN"


def _extract_id_list(value: Any) -> list[str]:
    items = _normalize_evolution_value(value)
    ids: list[str] = []
    for item in items:
        found = _ID_RE.findall(item.upper())
        if found:
            ids.extend(found)
        else:
            ids.append(item.upper())
    return list(dict.fromkeys(ids))


def audit_supersession_consistency(graph: TraceabilityGraph) -> list[str]:
    warnings: list[str] = []
    nodes = graph.nodes

    for node_id, node in nodes.items():
        status = str(node.metadata.get("status", "")).strip().lower()
        superseded_by = _extract_id_list(node.metadata.get("superseded_by"))
        supersedes = _extract_id_list(node.metadata.get("supersedes"))

        if status == "superseded" and not superseded_by:
            warnings.append(f"{node_id}: status is 'superseded' without 'superseded_by' target.")

        for target_id in superseded_by:
            target = nodes.get(target_id)
            if target is None:
                warnings.append(f"{node_id}: superseded_by references missing node '{target_id}'.")
                continue
            target_supersedes = _extract_id_list(target.metadata.get("supersedes"))
            if node_id not in target_supersedes:
                warnings.append(
                    f"{node_id}: superseded_by '{target_id}' lacks backlink in 'supersedes'."
                )

        for prev_id in supersedes:
            prev = nodes.get(prev_id)
            if prev is None:
                warnings.append(f"{node_id}: supersedes references missing node '{prev_id}'.")
                continue
            prev_superseded_by = _extract_id_list(prev.metadata.get("superseded_by"))
            if node_id not in prev_superseded_by:
                warnings.append(
                    f"{node_id}: supersedes '{prev_id}' lacks backlink in 'superseded_by'."
                )

    return warnings


def load_records(root_dir: Path, *, strict_evolution: bool = False) -> LoadResult:
    graph = TraceabilityGraph()
    result = LoadResult(graph=graph)

    if not root_dir.exists():
        result.errors.append(f"Records directory does not exist: {root_dir}")
        return result

    md_files = sorted(root_dir.rglob("*.md"))
    for path in md_files:
        result.loaded_files.append(path)
        text = path.read_text(encoding="utf-8")
        meta, _ = parse_frontmatter(text)

        raw_id = str(meta.get("id") or path.stem).strip().upper()
        record_type = _infer_record_type(raw_id, path, meta.get("type"))
        title = str(meta.get("title") or path.stem)

        metadata = dict(meta)
        for evo_key in EVOLUTION_KEYS:
            if evo_key in metadata:
                normalized = _normalize_evolution_value(metadata[evo_key])
                metadata[evo_key] = normalized[0] if len(normalized) == 1 else normalized

        node = GraphNode(
            node_id=raw_id,
            record_type=record_type,
            title=title,
            source_path=path,
            metadata=metadata,
        )
        graph.add_node(node)

        for key, value in meta.items():
            if key in EVOLUTION_KEYS or key in {"id", "type", "title", "status"}:
                continue
            if key.endswith("_ids") or key in {"depends_on", "implements", "verifies", "traces_to"}:
                for target_id in _extract_id_list(value):
                    graph.add_edge(
                        GraphEdge(
                            source_id=raw_id,
                            target_id=target_id,
                            relation=key,
                        )
                    )

    evo_warnings = audit_supersession_consistency(graph)
    result.warnings.extend(evo_warnings)
    if strict_evolution and evo_warnings:
        result.errors.extend(evo_warnings)

    return result
