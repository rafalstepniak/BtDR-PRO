#!/usr/bin/env python3
"""Synchronizes and normalizes YAML frontmatter in BtDR Markdown records."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records
from btdr_pro.lifecycle._frontmatter import (
    atomic_write_text,
    dump_frontmatter,
    normalize_list_field,
    split_frontmatter,
)

LIST_FIELDS = (
    "owners",
    "tags",
    "implements_bdr",
    "implements_sdr",
    "validates_bdr",
    "validates_sdr",
    "validates_adr",
    "supersedes",
    "superseded_by",
)


def _resolve_source_path(rec: Any) -> Path:
    raw_path = getattr(rec, "source_path", None)
    if raw_path is None:
        raise ValueError(f"Record '{rec.id}' is missing source_path.")
    return raw_path if isinstance(raw_path, Path) else Path(raw_path)


def sync_frontmatter(
    records_dir: Path,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Normalizes core identity and relationship fields across Markdown records."""
    records = load_btdr_records(records_dir)
    changed: list[str] = []

    for rec in records:
        path = _resolve_source_path(rec)
        if path.suffix.lower() not in {".md", ".markdown"}:
            continue
        raw = path.read_text(encoding="utf-8")
        fm, body = split_frontmatter(raw)
        if not fm:
            continue

        fm.setdefault("id", rec.id)
        if rec.record_type:
            fm["type"] = rec.record_type.upper()
        if rec.status:
            fm["status"] = rec.status

        for field_name in LIST_FIELDS:
            if field_name in fm:
                fm[field_name] = normalize_list_field(fm[field_name])

        rendered = dump_frontmatter(fm, body)
        if rendered != raw:
            changed.append(str(path))
            if not dry_run:
                atomic_write_text(path, rendered)

    return {
        "records_dir": str(records_dir),
        "dry_run": dry_run,
        "scanned_records": len(records),
        "changed_count": len(changed),
        "changed_files": sorted(changed),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Synchronize BtDR record frontmatter.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("lifecycle", require_signature=not args.allow_unsigned)
        result = sync_frontmatter(args.records_dir, dry_run=not args.apply)
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    except (FileNotFoundError, NotADirectoryError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
