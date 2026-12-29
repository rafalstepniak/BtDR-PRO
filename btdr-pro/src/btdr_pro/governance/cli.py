# src/btdr_pro/governance/cli.py
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.governance.evaluator import evaluate_governance_policy
from btdr_pro.governance.policy import load_policy


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate BtDR governance policy.")
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=None)
    parser.add_argument("--as-of", type=str, default=None)
    parser.add_argument("--allow-unsigned", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        require_package("governance", require_signature=not args.allow_unsigned)
        policy = load_policy(args.policy)
        ref_date = date.fromisoformat(args.as_of) if args.as_of else None
        result = evaluate_governance_policy(args.records_dir, policy, as_of=ref_date)
        sys.stdout.write(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return result.exit_code
    except (FileNotFoundError, NotADirectoryError, ValueError, LicenseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
