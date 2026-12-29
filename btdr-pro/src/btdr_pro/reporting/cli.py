from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, cast

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.reporting.contracts import ReportFormat, ReportInput, ReportProfile
from btdr_pro.reporting.generator import build_report

_VALID_PROFILES: tuple[ReportProfile, ...] = (
    "delivery",
    "engineering",
    "qa",
    "executive",
    "audit",
)


def _load_optional_json(path: Path | None, label: str) -> dict[str, Any] | None:
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"{label} JSON must be an object")
    return data


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate BtDR-PRO executive, delivery, engineering, QA or audit report."
    )
    parser.add_argument("--governance", type=Path, default=None, help="Path to governance JSON")
    parser.add_argument("--lifecycle", type=Path, default=None, help="Path to lifecycle JSON")
    parser.add_argument("--traceability", type=Path, default=None, help="Path to traceability JSON")
    parser.add_argument(
        "--profile",
        choices=_VALID_PROFILES,
        default="delivery",
        help="Target report audience profile (default: delivery)",
    )
    parser.add_argument(
        "--include-audit",
        action="store_true",
        help="Include audit/attestation section regardless of profile",
    )
    parser.add_argument(
        "--format",
        choices=("json", "md"),
        default="json",
        help="Output format (default: json)",
    )
    parser.add_argument(
        "--allow-unsigned",
        action="store_true",
        help="Allow unsigned/dev license validation when permitted by environment",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        require_package("reporting", require_signature=not args.allow_unsigned)
    except LicenseError as exc:
        print(f"License error: {exc}", file=sys.stderr)
        return 1

    try:
        governance = _load_optional_json(args.governance, "governance")
        lifecycle = _load_optional_json(args.lifecycle, "lifecycle")
        traceability = _load_optional_json(args.traceability, "traceability")

        report_input = ReportInput(
            governance=governance,
            lifecycle=lifecycle,
            traceability=traceability,
            profile=cast(ReportProfile, args.profile),
            include_audit=bool(args.include_audit),
        )
        summary = build_report(report_input)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    output_format = cast(ReportFormat, args.format)
    if output_format == "md":
        print(summary.markdown)
    else:
        payload = {
            "status": summary.status,
            "exit_code": summary.exit_code,
            "profile": summary.profile,
            "counts": summary.counts,
            "warnings": summary.warnings,
            "sources_present": summary.sources_present,
            "sources_missing": summary.sources_missing,
            "next_actions": summary.next_actions,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))

    return summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
