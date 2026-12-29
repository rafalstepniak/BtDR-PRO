from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from btdr_pro.core.loader import load_btdr_records
from btdr_pro.governance.policy import GovernancePolicy, Severity


@dataclass(frozen=True)
class PolicyFinding:
    record_id: str
    rule: str
    severity: Severity
    message: str


@dataclass(frozen=True)
class EvaluationResult:
    policy_id: str
    status: LiteralStatus
    exit_code: int
    findings: list[PolicyFinding]

    def to_dict(self) -> dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "status": self.status,
            "exit_code": self.exit_code,
            "findings": [asdict(f) for f in self.findings],
        }


LiteralStatus = str


def _parse_iso_date(raw: Any) -> date | None:
    if not raw:
        return None
    text = str(raw).strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def evaluate_governance_policy(
    records_dir: Path,
    policy: GovernancePolicy | dict[str, Any] | None = None,
    *,
    as_of: date | None = None,
) -> EvaluationResult:
    """Evaluates lightweight policy rules over BtDR records without mutating files."""
    cfg = policy if isinstance(policy, GovernancePolicy) else GovernancePolicy.from_dict(policy)
    ref_date = as_of or date.today()
    records = load_btdr_records(records_dir)
    findings: list[PolicyFinding] = []

    allowed_set = set(cfg.allowed_statuses)

    for rec in records:
        rec_type = (rec.record_type or "").strip().upper()
        meta = rec.metadata if isinstance(rec.metadata, dict) else {}

        for field_name in cfg.required_fields.get(rec_type, []):
            val = meta.get(field_name)
            if val is None or val == "" or val == []:
                findings.append(
                    PolicyFinding(
                        record_id=rec.id,
                        rule=f"required_field:{field_name}",
                        severity=cfg.severity,
                        message=f"Missing required metadata field '{field_name}'.",
                    )
                )

        if allowed_set:
            status_norm = (rec.status or "").strip().lower()
            if status_norm not in allowed_set:
                findings.append(
                    PolicyFinding(
                        record_id=rec.id,
                        rule="allowed_statuses",
                        severity=cfg.severity,
                        message=f"Status '{rec.status}' is not in allowed_statuses.",
                    )
                )

        if cfg.max_age_days is not None:
            is_autonomous = bool(meta.get("autonomous"))
            if not (is_autonomous and cfg.exempt_autonomous):
                anchor = _parse_iso_date(meta.get("effective_from")) or _parse_iso_date(meta.get("date"))
                if anchor is not None:
                    age_days = (ref_date - anchor).days
                    if age_days > cfg.max_age_days:
                        findings.append(
                            PolicyFinding(
                                record_id=rec.id,
                                rule="max_age_days",
                                severity="warn",
                                message=f"Record age {age_days}d exceeds {cfg.max_age_days}d.",
                            )
                        )

    has_block = any(f.severity == "block" for f in findings)
    status = "block" if has_block else ("warn" if findings else "pass")
    exit_code = 1 if has_block else 0
    return EvaluationResult(
        policy_id=cfg.policy_id,
        status=status,
        exit_code=exit_code,
        findings=findings,
    )
