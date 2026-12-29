from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.reporting.contracts import ReportInput
from btdr_pro.reporting.generator import build_report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build aggregated BtDR executive report.")
    parser.add_argument("--governance", type=Path, default=None)
    parser.add_argument("--lifecycle", type=Path, default=None)
    parser.add_argument("--traceability", type=Path, default=None)
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--max-top-findings", type=int, default=10)
    parser.add_argument("--fail-on-warn", action="store_true")
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def _load_json_object(path: Path | None, label: str) -> dict[str, Any] | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise TypeError(f"{label} JSON must be an object, got {type(raw).__name__}")
    return raw


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("reporting", require_signature=not args.allow_unsigned)
        report_input = ReportInput(
            governance=_load_json_object(args.governance, "governance"),
            lifecycle=_load_json_object(args.lifecycle, "lifecycle"),
            traceability=_load_json_object(args.traceability, "traceability"),
        )
        summary = build_report(
            report_input,
            max_top_findings=args.max_top_findings,
            fail_on_warn=args.fail_on_warn,
        )
        if args.format == "md":
            sys.stdout.write(summary.markdown)
        else:
            sys.stdout.write(json.dumps(summary.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return summary.exit_code
    except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
