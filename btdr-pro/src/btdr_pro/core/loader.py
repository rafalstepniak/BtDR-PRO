"""Markdown/YAML frontmatter loader and supersession auditor for BtDR-PRO records."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .graph import EVOLUTION_KEYS

VALID_RECORD_TYPES: tuple[str, ...] = (
    "ADR",
    "BDR",
    "SDR",
    "TDR",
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
class BtdrRecord:
    id: str
    record_type: str
    title: str
    status: str = ""
    source_path: Path | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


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
    text = str(value).strip()
    return [text] if text else []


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
    if isinstance(raw_type, str) and raw_type.strip():
        return raw_type.strip().upper()
    return "UNKNOWN"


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


def parse_record_file(path: Path) -> BtdrRecord:
    text = path.read_text(encoding="utf-8")
    meta, _ = parse_frontmatter(text)

    record_id = str(meta.get("id") or path.stem).strip().upper()
    record_type = _infer_record_type(record_id, path, meta.get("type"))
    title = str(meta.get("title") or path.stem)
    status = str(meta.get("status") or "").strip()

    metadata = dict(meta)
    for evo_key in EVOLUTION_KEYS:
        if evo_key in metadata:
            normalized = _normalize_evolution_value(metadata[evo_key])
            metadata[evo_key] = normalized[0] if len(normalized) == 1 else normalized

    return BtdrRecord(
        id=record_id,
        record_type=record_type,
        title=title,
        status=status,
        source_path=path,
        metadata=metadata,
    )


def audit_supersession_consistency(records: list[BtdrRecord]) -> list[dict[str, Any]]:
    by_id: dict[str, BtdrRecord] = {rec.id: rec for rec in records}
    findings: list[dict[str, Any]] = []

    for rec in records:
        status = rec.status.strip().lower()
        superseded_by = _extract_id_list(rec.metadata.get("superseded_by"))
        supersedes = _extract_id_list(rec.metadata.get("supersedes"))

        if status == "superseded" and not superseded_by:
            msg = f"{rec.id}: status is 'superseded' without 'superseded_by' target."
            rec.warnings.append(msg)
            findings.append(
                {"kind": "superseded_without_successor_ref", "record_id": rec.id, "message": msg}
            )

        for target_id in superseded_by:
            target = by_id.get(target_id)
            if target is None:
                msg = f"{rec.id}: superseded_by references missing node '{target_id}'."
                rec.warnings.append(msg)
                findings.append(
                    {
                        "kind": "missing_successor_record",
                        "record_id": rec.id,
                        "target_id": target_id,
                        "message": msg,
                    }
                )
                continue
            target_supersedes = _extract_id_list(target.metadata.get("supersedes"))
            if rec.id not in target_supersedes:
                msg = f"{rec.id}: superseded_by '{target_id}' lacks backlink in 'supersedes'."
                rec.warnings.append(msg)
                findings.append(
                    {
                        "kind": "missing_backlink_supersedes",
                        "record_id": rec.id,
                        "target_id": target_id,
                        "message": msg,
                    }
                )

        for prev_id in supersedes:
            prev = by_id.get(prev_id)
            if prev is None:
                msg = f"{rec.id}: supersedes references missing node '{prev_id}'."
                rec.warnings.append(msg)
                findings.append(
                    {
                        "kind": "missing_predecessor_record",
                        "record_id": rec.id,
                        "target_id": prev_id,
                        "message": msg,
                    }
                )
                continue
            prev_superseded_by = _extract_id_list(prev.metadata.get("superseded_by"))
            if rec.id not in prev_superseded_by:
                msg = f"{rec.id}: supersedes '{prev_id}' lacks backlink in 'superseded_by'."
                prev.warnings.append(msg)
                findings.append(
                    {
                        "kind": "missing_backlink_superseded_by",
                        "record_id": rec.id,
                        "target_id": prev_id,
                        "message": msg,
                    }
                )

    return findings


def load_btdr_records(
    root_dir: Path,
    *,
    strict_evolution: bool = False,
    recursive: bool = True,
) -> list[BtdrRecord]:
    if not root_dir.exists():
        raise FileNotFoundError(f"Records directory does not exist: {root_dir}")
    if not root_dir.is_dir():
        raise NotADirectoryError(f"Records path is not a directory: {root_dir}")

    md_files = sorted(root_dir.rglob("*.md") if recursive else root_dir.glob("*.md"))
    records = [parse_record_file(path) for path in md_files]
    findings = audit_supersession_consistency(records)
    if strict_evolution and findings:
        details = "; ".join(str(item["message"]) for item in findings)
        raise ValueError(f"Evolution consistency check failed: {details}")
    return records
