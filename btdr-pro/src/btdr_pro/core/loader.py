#!/usr/bin/env python3
"""Loads and normalizes BtDR decision records from Markdown/YAML/JSON sources."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Canonical record types and lifecycle statuses defined by the BtDR Framework.
VALID_RECORD_TYPES: tuple[str, ...] = ("BDR", "SDR", "ADR", "TDR")
VALID_LIFECYCLE_STATUSES: tuple[str, ...] = (
    "Draft",
    "Proposed",
    "Accepted",
    "Rejected",
    "Deprecated",
    "Superseded",
)

LINKAGE_LIST_KEYS: tuple[str, ...] = (
    "business_initiatives",
    "regulatory_refs",
    "implements_bdr",
    "implements_sdr",
    "validates_bdr",
    "validates_sdr",
    "validates_adr",
    "tags",
    "owners",
)

LINKAGE_SCALAR_OR_LIST_KEYS: tuple[str, ...] = ("supersedes", "superseded_by")

_FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


@dataclass
class BtdrRecord:
    """Normalized representation of a single BtDR decision record."""

    id: str
    record_type: str
    title: str = ""
    status: str = "Draft"
    date: str = ""
    effective_from: str = ""
    owners: list[str] = field(default_factory=list)
    scope: str | None = None
    layer: str | None = None
    source_path: str | None = None
    body: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "record_type": self.record_type,
            "type": self.record_type.lower(),
            "title": self.title,
            "status": self.status,
            "date": self.date,
            "effective_from": self.effective_from,
            "owners": list(self.owners),
            "scope": self.scope,
            "layer": self.layer,
            "source_path": self.source_path,
            "warnings": list(self.warnings),
            "metadata": dict(self.metadata),
        }


def _parse_simple_yaml_block(block: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_list_key: str | None = None

    for raw_line in block.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if stripped.startswith("- ") and current_list_key is not None:
            item_raw = stripped[2:].strip()
            item_val = _coerce_scalar(item_raw)
            data.setdefault(current_list_key, [])
            if isinstance(data[current_list_key], list):
                data[current_list_key].append(item_val)
            continue

        if ":" not in stripped:
            continue

        key, val_raw = stripped.split(":", 1)
        key = key.strip()
        val_str = val_raw.strip()
        current_list_key = None

        if val_str == "":
            data[key] = []
            current_list_key = key
            continue

        if val_str.startswith("[") and val_str.endswith("]"):
            inner = val_str[1:-1].strip()
            if not inner:
                data[key] = []
            else:
                items = [_coerce_scalar(part.strip()) for part in inner.split(",")]
                data[key] = [item for item in items if item != ""]
            continue

        data[key] = _coerce_scalar(val_str)

    return data


def _coerce_scalar(raw: str) -> Any:
    val = raw.strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        return val[1:-1]
    lowered = val.lower()
    if lowered in ("null", "none", "~"):
        return None
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    return val


def _normalize_id_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",")]
        return [p for p in parts if p and p.lower() not in ("null", "none")]
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for item in value:
            if item is not None:
                text = str(item).strip()
                if text and text.lower() not in ("null", "none"):
                    out.append(text)
        return out
    return []


def _normalize_scalar_id(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple, set)):
        items = _normalize_id_list(value)
        return items[0] if items else None
    text = str(value).strip()
    if not text or text.lower() in ("null", "none", ""):
        return None
    return text


def _normalize_evolution_value(value: Any) -> str | list[str] | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple, set)):
        items = _normalize_id_list(value)
        if not items:
            return None
        return items[0] if len(items) == 1 else items
    return _normalize_scalar_id(value)


def _infer_record_type(raw_type: Any, record_id: str, file_path: Path) -> str:
    if isinstance(raw_type, str) and raw_type.strip():
        candidate = raw_type.strip().upper()
        if candidate in VALID_RECORD_TYPES:
            return candidate
    prefix_source = record_id.upper() or file_path.stem.upper()
    for rtype in VALID_RECORD_TYPES:
        if prefix_source.startswith(f"{rtype}-") or prefix_source.startswith(rtype):
            return rtype
    return raw_type.strip().upper() if isinstance(raw_type, str) and raw_type.strip() else "UNKNOWN"


def _normalize_status(raw_status: Any) -> str:
    if not isinstance(raw_status, str) or not raw_status.strip():
        return "Draft"
    clean = raw_status.strip()
    for canonical in VALID_LIFECYCLE_STATUSES:
        if clean.lower() == canonical.lower():
            return canonical
    return clean


def _collect_non_blocking_warnings(
    record_id: str,
    status: str,
    date_val: str,
    owners: list[str],
    supersedes: str | list[str] | None,
    superseded_by: str | list[str] | None,
) -> list[str]:
    warnings: list[str] = []
    if not owners:
        warnings.append(f"{record_id}: missing 'owners'")
    if not date_val:
        warnings.append(f"{record_id}: missing 'date'")
    if status == "Superseded" and not superseded_by:
        hint = f" (successor declares supersedes={supersedes})" if supersedes else ""
        warnings.append(f"{record_id}: status is Superseded without 'superseded_by'{hint}")
    return warnings


def parse_record_file(file_path: Path) -> BtdrRecord | None:
    """Parses a single record file (.md, .markdown, .yaml, .yml, .json)."""
    resolved_path = file_path.resolve()
    suffix = resolved_path.suffix.lower()
    content = resolved_path.read_text(encoding="utf-8")

    meta: dict[str, Any] = {}
    body: str = content

    if suffix == ".json":
        loaded = json.loads(content)
        if not isinstance(loaded, dict):
            return None
        meta = dict(loaded)
        body = str(meta.pop("body", ""))
    elif suffix in (".yaml", ".yml"):
        meta = _parse_simple_yaml_block(content)
        body = ""
    elif suffix in (".md", ".markdown"):
        match = _FRONTMATTER_RE.match(content)
        if not match:
            return None
        meta = _parse_simple_yaml_block(match.group(1))
        body = content[match.end() :].strip()
    else:
        return None

    record_id = str(meta.get("id") or resolved_path.stem).strip()
    if not record_id:
        return None

    record_type = _infer_record_type(
        meta.get("type") or meta.get("record_type"), record_id, resolved_path
    )
    status = _normalize_status(meta.get("status"))
    title = str(meta.get("title") or record_id).strip()
    date_val = str(meta.get("date") or "").strip()
    effective_from_val = str(meta.get("effective_from") or "").strip()
    owners = _normalize_id_list(meta.get("owners"))

    normalized_meta: dict[str, Any] = dict(meta)
    normalized_meta["id"] = record_id
    normalized_meta["type"] = record_type.lower()
    normalized_meta["status"] = status
    normalized_meta["date"] = date_val
    normalized_meta["effective_from"] = effective_from_val
    normalized_meta["owners"] = owners

    for list_key in LINKAGE_LIST_KEYS:
        if list_key in meta:
            normalized_meta[list_key] = _normalize_id_list(meta.get(list_key))

    for evol_key in LINKAGE_SCALAR_OR_LIST_KEYS:
        if evol_key in meta:
            normalized_meta[evol_key] = _normalize_evolution_value(meta.get(evol_key))

    supersedes_val = _normalize_evolution_value(normalized_meta.get("supersedes"))
    superseded_by_val = _normalize_evolution_value(normalized_meta.get("superseded_by"))

    scope_val: str | None = None
    for scope_candidate in ("scope", "domain", "system"):
        raw_s = normalized_meta.get(scope_candidate)
        if isinstance(raw_s, str) and raw_s.strip():
            scope_val = raw_s.strip()
            break
    if scope_val is None and normalized_meta.get("business_initiatives"):
        scope_val = str(normalized_meta["business_initiatives"][0])

    default_layers = {
        "BDR": "business",
        "SDR": "system",
        "ADR": "architecture",
        "TDR": "verification",
    }
    raw_layer = normalized_meta.get("layer")
    layer_val = (
        raw_layer.strip().lower()
        if isinstance(raw_layer, str) and raw_layer.strip()
        else default_layers.get(record_type)
    )

    normalized_meta.setdefault("scope", scope_val)
    normalized_meta.setdefault("layer", layer_val)

    warnings = _collect_non_blocking_warnings(
        record_id=record_id,
        status=status,
        date_val=date_val,
        owners=owners,
        supersedes=supersedes_val,
        superseded_by=superseded_by_val,
    )

    return BtdrRecord(
        id=record_id,
        record_type=record_type,
        title=title,
        status=status,
        date=date_val,
        effective_from=effective_from_val,
        owners=owners,
        scope=scope_val,
        layer=layer_val,
        source_path=str(resolved_path),
        body=body,
        metadata=normalized_meta,
        warnings=warnings,
    )


def audit_supersession_consistency(records: list[BtdrRecord]) -> list[dict[str, str]]:
    """On-demand backwards-consistency check for supersedes / superseded_by links."""
    by_id = {rec.id: rec for rec in records}
    findings: list[dict[str, str]] = []

    for rec in records:
        supersedes_ids = _normalize_id_list(rec.metadata.get("supersedes"))
        superseded_by_ids = _normalize_id_list(rec.metadata.get("superseded_by"))

        for old_id in supersedes_ids:
            target = by_id.get(old_id)
            if target is None:
                findings.append(
                    {
                        "record_id": rec.id,
                        "kind": "dangling_supersedes",
                        "detail": f"supersedes points to missing record '{old_id}'",
                    }
                )
            else:
                target_by = _normalize_id_list(target.metadata.get("superseded_by"))
                if rec.id not in target_by:
                    findings.append(
                        {
                            "record_id": target.id,
                            "kind": "missing_backlink_superseded_by",
                            "detail": (
                                f"expected superseded_by to include '{rec.id}' from successor '{rec.id}' "
                                f"(found {target_by})"
                            ),
                        }
                    )

        if rec.status == "Superseded" and not superseded_by_ids:
            findings.append(
                {
                    "record_id": rec.id,
                    "kind": "superseded_without_successor_ref",
                    "detail": "status is Superseded without superseded_by",
                }
            )
        for next_id in superseded_by_ids:
            if next_id not in by_id:
                findings.append(
                    {
                        "record_id": rec.id,
                        "kind": "dangling_superseded_by",
                        "detail": f"superseded_by points to missing record '{next_id}'",
                    }
                )

    return findings


def load_btdr_records(records_dir: Path | str, recursive: bool = True) -> list[BtdrRecord]:
    """Loads and sorts by ID all BtDR records from the target directory."""
    root = Path(records_dir)
    if not root.exists():
        raise FileNotFoundError(f"Records directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Target path is not a directory: {root}")

    iterator = root.rglob("*") if recursive else root.glob("*")
    records: list[BtdrRecord] = []

    for candidate in sorted(iterator):
        if not candidate.is_file():
            continue
        if candidate.name.startswith(".") or candidate.name.lower().startswith("readme"):
            continue
        parsed = parse_record_file(candidate)
        if parsed is not None:
            records.append(parsed)

    records.sort(key=lambda rec: rec.id)
    return records
