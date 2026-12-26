#!/usr/bin/env python3
"""Detects stale or aging BtDR decision records."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.core.loader import load_btdr_records

TERMINAL_STATUSES = {"rejected", "deprecated", "superseded", "retired"}


def _parse_iso_date(raw: Any) -> date | None:
    if not raw:
        return None
    text = str(raw).strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def detect_stale_decisions(
    records_dir: Path,
    *,
    max_age_days: int = 180,
    as_of: date | None = None,
    include_autonomous: bool = False,
) -> dict[str, Any]:
    """Identifies non-terminal records exceeding max_age_days since effective_from/date."""
    if max_age_days < 0:
        raise ValueError("max_age_days must be non-negative.")

    ref_date = as_of or date.today()
    records = load_btdr_records(records_dir)
    stale: list[dict[str, Any]] = []

    for rec in records:
        status_lower = (rec.status or "").strip().lower()
        if status_lower in TERMINAL_STATUSES:
            continue

        meta = rec.metadata if isinstance(rec.metadata, dict) else {}
        is_autonomous = bool(meta.get("autonomous"))
        if is_autonomous and not include_autonomous:
            continue

        anchor = _parse_iso_date(meta.get("effective_from")) or _parse_iso_date(meta.get("date"))
        if anchor is None:
            continue

        age_days = (ref_date - anchor).days
        if age_days > max_age_days:
            stale.append(
                {
                    "record_id": rec.id,
                    "record_type": (rec.record_type or "").upper(),
                    "status": rec.status,
                    "anchor_date": anchor.isoformat(),
                    "age_days": age_days,
                    "recommendation": (
                        "review_or_deprecate" if status_lower == "accepted" else "triage"
                    ),
                }
            )

    stale.sort(key=lambda item: (-item["age_days"], item["record_id"]))
    return {
        "as_of": ref_date.isoformat(),
        "max_age_days": max_age_days,
        "total_records": len(records),
        "stale_count": len(stale),
        "stale_records": stale,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Detect stale BtDR decision records.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--max-age-days", type=int, default=180)
    parser.add_argument("--as-of", type=str, default=None)
    parser.add_argument("--include-autonomous", action="store_true")
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("lifecycle", require_signature=not args.allow_unsigned)
        ref_date = date.fromisoformat(args.as_of) if args.as_of else None
        result = detect_stale_decisions(
            args.records_dir,
            max_age_days=args.max_age_days,
            as_of=ref_date,
            include_autonomous=args.include_autonomous,
        )
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    except (FileNotFoundError, NotADirectoryError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
