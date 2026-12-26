#!/usr/bin/env python3
"""Controlled supersession of BtDR decision records."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"proposed", "rejected"},
    "proposed": {"draft", "accepted", "rejected"},
    "accepted": {"superseded", "deprecated"},
    "superseded": {"superseded"},
    "deprecated": {"deprecated"},
    "rejected": set(),
}


class LifecycleTransitionError(ValueError):
    """Raised when a lifecycle transition violates BtDR state rules."""


def _normalize_list_field(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for item in value:
            if item is not None:
                cleaned = str(item).strip()
                if cleaned and cleaned not in out:
                    out.append(cleaned)
        return out
    return [str(value).strip()]


def _split_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    lines = raw_text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, raw_text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, raw_text
    fm_lines = lines[1:end_idx]
    body = "".join(lines[end_idx + 1 :])
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw in fm_lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key:
            data.setdefault(current_key, []).append(stripped[2:].strip().strip('"').strip("'"))
            continue
        if ":" in raw:
            key, val = raw.split(":", 1)
            key = key.strip()
            val_clean = val.strip().strip('"').strip("'")
            current_key = key
            if val_clean == "":
                data[key] = []
            elif val_clean.lower() in {"true", "false"}:
                data[key] = val_clean.lower() == "true"
            else:
                data[key] = val_clean
    return data, body


def _dump_frontmatter(data: dict[str, Any], body: str) -> str:
    out_lines = ["---"]
    for key, val in data.items():
        if isinstance(val, list):
            if not val:
                out_lines.append(f"{key}: []")
            else:
                out_lines.append(f"{key}:")
                for item in val:
                    out_lines.append(f"  - {item}")
        elif isinstance(val, bool):
            out_lines.append(f"{key}: {'true' if val else 'false'}")
        else:
            out_lines.append(f"{key}: {val}")
    out_lines.append("---")
    content = "\n".join(out_lines) + "\n"
    if body:
        return content + (body if body.startswith("\n") else "\n" + body)
    return content


def validate_transition(current_status: str, target_status: str) -> None:
    cur = current_status.strip().lower()
    tgt = target_status.strip().lower()
    allowed = ALLOWED_TRANSITIONS.get(cur, set())
    if tgt not in allowed:
        raise LifecycleTransitionError(
            f"Invalid lifecycle transition: '{current_status}' -> '{target_status}'"
        )


def supersede_record(
    records_dir: Path,
    record_id: str,
    successor_id: str,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Marks record_id as Superseded by successor_id and links supersedes on successor."""
    source_id = record_id.strip()
    target_id = successor_id.strip()
    if not source_id or not target_id:
        raise ValueError("Both record_id and successor_id are required.")
    if source_id == target_id:
        raise LifecycleTransitionError("A record cannot supersede itself.")

    records = load_btdr_records(records_dir)
    by_id = {rec.id: rec for rec in records}
    if source_id not in by_id:
        raise FileNotFoundError(f"Record not found: {source_id}")

    source_rec = by_id[source_id]
    validate_transition(source_rec.status, "Superseded")

    updated_files: list[str] = []
    source_path = Path(source_rec.source_path)
    raw_source = source_path.read_text(encoding="utf-8")
    src_fm, src_body = _split_frontmatter(raw_source)
    src_fm["id"] = src_fm.get("id") or source_id
    src_fm["status"] = "Superseded"
    successors = _normalize_list_field(src_fm.get("superseded_by"))
    if target_id not in successors:
        successors.append(target_id)
    src_fm["superseded_by"] = successors

    new_source_text = _dump_frontmatter(src_fm, src_body)
    if new_source_text != raw_source:
        updated_files.append(str(source_path))
        if not dry_run:
            source_path.write_text(new_source_text, encoding="utf-8")

    successor_rec = by_id.get(target_id)
    if successor_rec is not None:
        succ_path = Path(successor_rec.source_path)
        raw_succ = succ_path.read_text(encoding="utf-8")
        succ_fm, succ_body = _split_frontmatter(raw_succ)
        supersedes = _normalize_list_field(succ_fm.get("supersedes"))
        if source_id not in supersedes:
            supersedes.append(source_id)
        succ_fm["supersedes"] = supersedes
        new_succ_text = _dump_frontmatter(succ_fm, succ_body)
        if new_succ_text != raw_succ:
            updated_files.append(str(succ_path))
            if not dry_run:
                succ_path.write_text(new_succ_text, encoding="utf-8")

    return {
        "record_id": source_id,
        "successor_id": target_id,
        "new_status": "Superseded",
        "dry_run": dry_run,
        "successor_exists_in_dir": successor_rec is not None,
        "updated_files": sorted(set(updated_files)),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Supersede a BtDR decision record.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--record-id", type=str, required=True)
    parser.add_argument("--successor-id", type=str, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("lifecycle", require_signature=not args.allow_unsigned)
        result = supersede_record(
            args.records_dir,
            args.record_id,
            args.successor_id,
            dry_run=not args.apply,
        )
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    except (FileNotFoundError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
