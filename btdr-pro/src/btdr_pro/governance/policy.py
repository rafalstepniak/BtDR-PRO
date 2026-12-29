from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

Severity = Literal["warn", "block"]


@dataclass(frozen=True)
class GovernancePolicy:
    policy_id: str = "default"
    severity: Severity = "warn"
    required_fields: dict[str, list[str]] = field(default_factory=dict)
    allowed_statuses: list[str] = field(default_factory=list)
    max_age_days: int | None = None
    exempt_autonomous: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> GovernancePolicy:
        raw = {} if data is None else data
        if not isinstance(raw, dict):
            raise TypeError("Governance policy must be a JSON/YAML object.")

        sev_raw = str(raw.get("severity", "warn")).strip().lower()
        if sev_raw not in {"warn", "block"}:
            raise ValueError(f"Invalid policy severity: '{sev_raw}'.")
        severity: Severity = "block" if sev_raw == "block" else "warn"

        req_raw = raw.get("required_fields", {})
        if not isinstance(req_raw, dict):
            raise TypeError("Policy 'required_fields' must be an object.")
        required_fields: dict[str, list[str]] = {}
        for rec_type, fields in req_raw.items():
            if not isinstance(fields, list):
                raise TypeError(f"required_fields['{rec_type}'] must be a list.")
            required_fields[str(rec_type).strip().upper()] = [
                str(f).strip() for f in fields if str(f).strip()
            ]

        statuses_raw = raw.get("allowed_statuses", [])
        if not isinstance(statuses_raw, list):
            raise TypeError("Policy 'allowed_statuses' must be a list.")
        allowed_statuses = [str(s).strip().lower() for s in statuses_raw if str(s).strip()]

        max_age_raw = raw.get("max_age_days")
        max_age_days: int | None = None
        if max_age_raw is not None:
            max_age_days = int(max_age_raw)
            if max_age_days < 0:
                raise ValueError("Policy 'max_age_days' must be non-negative.")

        return cls(
            policy_id=str(raw.get("policy_id", "default")).strip() or "default",
            severity=severity,
            required_fields=required_fields,
            allowed_statuses=allowed_statuses,
            max_age_days=max_age_days,
            exempt_autonomous=bool(raw.get("exempt_autonomous", True)),
        )


def load_policy(policy_path: Path | None) -> GovernancePolicy:
    """Loads an optional JSON/YAML governance policy file."""
    if policy_path is None:
        return GovernancePolicy()
    if not policy_path.exists():
        raise FileNotFoundError(f"Governance policy not found: {policy_path}")

    text = policy_path.read_text(encoding="utf-8")
    suffix = policy_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(text)
    elif suffix in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ValueError(
                "YAML policy requires PyYAML; use a .json policy or install PyYAML."
            ) from exc
        data = yaml.safe_load(text)
    else:
        raise ValueError(f"Unsupported policy file extension: '{suffix}'.")

    return GovernancePolicy.from_dict(data)
