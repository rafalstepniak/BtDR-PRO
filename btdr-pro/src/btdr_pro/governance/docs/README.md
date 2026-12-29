# BtDR-PRO Governance (`btdr_pro.governance`)

Standalone, lightweight policy evaluation module for BtDR Markdown decision records. It validates declarative JSON/YAML rules and returns a gate verdict (`pass`, `warn`, `block`) without introducing a workflow engine or mutating record files.

## Architecture & Guarantees

* **Module independence:** Depends only on `btdr_pro.core` (`load_btdr_records`, `require_package`). No hard dependency on `lifecycle`, `traceability`, or `reporting`.
* **Read-only evaluation:** Never edits Markdown frontmatter or record bodies; safe for parallel CI checks.
* **No reporting duplication:** Emits minimal gate output (`policy_id`, `status`, `exit_code`, `findings`) intended for CI gates or optional downstream aggregation by `reporting`.
* **Licensing guard:** CLI enforces `require_package("governance", require_signature=not args.allow_unsigned)`.

## Module Components

| Component | Role | Key Export / CLI |
| --- | --- | --- |
| `__init__.py` | Public exports | `GovernancePolicy`, `load_policy`, `EvaluationResult`, `PolicyFinding`, `evaluate_governance_policy` |
| `policy.py` | Parses and validates optional JSON/YAML policy definitions | `GovernancePolicy`, `load_policy(policy_path)` |
| `evaluator.py` | Evaluates `required_fields`, `allowed_statuses`, and `max_age_days` | `evaluate_governance_policy(...)`, `EvaluationResult`, `PolicyFinding` |
| `cli.py` | JSON CLI entrypoint with exit code `0` (`pass`/`warn`) or `1` (`block`/error) | `python -m btdr_pro.governance.cli` |

## Policy Contract (JSON / YAML)

```json
{
  "policy_id": "org-default",
  "severity": "warn",
  "required_fields": {
    "ADR": ["owners", "effective_from"]
  },
  "allowed_statuses": ["Draft", "Proposed", "Accepted", "Superseded", "Deprecated", "Rejected"],
  "max_age_days": 180,
  "exempt_autonomous": true
}
```

* When `--policy` is omitted, `load_policy(None)` returns a default `GovernancePolicy` (safe baseline mode).
* `.yaml` / `.yml` policies require `PyYAML`; otherwise `load_policy` raises `ValueError`.

## CLI Usage

```bash
python -m btdr_pro.governance.cli --records-dir ./records --allow-unsigned
python -m btdr_pro.governance.cli --records-dir ./records --policy ./governance-policy.json --as-of 2026-12-29 --allow-unsigned
```

## Python API Usage

```python
from datetime import date
from pathlib import Path

from btdr_pro.governance import evaluate_governance_policy, load_policy

policy = load_policy(Path("./governance-policy.json"))
result = evaluate_governance_policy(
    Path("./records"),
    policy=policy,
    as_of=date(2026, 12, 29),
)
print(result.status, result.exit_code, len(result.findings))
```

## Operational Notes & Edge Cases

* **Exit codes:** `block` findings produce `exit_code = 1`; `warn`-only results return `exit_code = 0` by default.
* **Age calculation:** Uses `effective_from` or `date` truncated to `[:10]` and skips records with missing or invalid ISO dates.
* **Autonomous records:** Records with `autonomous: true` are exempted from `max_age_days` when `exempt_autonomous` is `true`.
