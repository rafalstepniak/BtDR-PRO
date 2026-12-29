from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.governance import (
    GovernancePolicy,
    evaluate_governance_policy,
    load_policy,
)
from btdr_pro.governance.cli import main as governance_main


def _write_record(path: Path, frontmatter: str, body: str = "# Body\n") -> None:
    path.write_text(f"---\n{frontmatter.strip()}\n---\n\n{body}", encoding="utf-8")


def test_evaluate_without_policy_passes(tmp_path: Path) -> None:
    _write_record(
        tmp_path / "ADR-0001.md",
        """
        id: ADR-0001
        type: ADR
        status: Accepted
        """,
    )
    result = evaluate_governance_policy(tmp_path, policy=None)
    assert result.status == "pass"
    assert result.exit_code == 0
    assert result.findings == []


def test_required_fields_block_and_warn(tmp_path: Path) -> None:
    _write_record(
        tmp_path / "ADR-0001.md",
        """
        id: ADR-0001
        type: ADR
        status: Accepted
        """,
    )

    warn_policy = GovernancePolicy.from_dict(
        {"policy_id": "p-warn", "severity": "warn", "required_fields": {"ADR": ["owners"]}}
    )
    warn_res = evaluate_governance_policy(tmp_path, warn_policy)
    assert warn_res.status == "warn"
    assert warn_res.exit_code == 0
    assert len(warn_res.findings) == 1
    assert warn_res.findings[0].rule == "required_field:owners"

    block_policy = GovernancePolicy.from_dict(
        {"policy_id": "p-block", "severity": "block", "required_fields": {"ADR": ["owners"]}}
    )
    block_res = evaluate_governance_policy(tmp_path, block_policy)
    assert block_res.status == "block"
    assert block_res.exit_code == 1
    assert block_res.findings[0].severity == "block"


def test_allowed_statuses_violation(tmp_path: Path) -> None:
    _write_record(
        tmp_path / "ADR-0002.md",
        """
        id: ADR-0002
        type: ADR
        status: LegacyCustom
        """,
    )
    policy = GovernancePolicy.from_dict(
        {
            "severity": "block",
            "allowed_statuses": ["Draft", "Proposed", "Accepted"],
        }
    )
    res = evaluate_governance_policy(tmp_path, policy)
    assert res.status == "block"
    assert res.exit_code == 1
    assert res.findings[0].rule == "allowed_statuses"


def test_max_age_days_respects_autonomous_exemption(tmp_path: Path) -> None:
    _write_record(
        tmp_path / "ADR-0003.md",
        """
        id: ADR-0003
        type: ADR
        status: Accepted
        effective_from: 2025-01-01
        """,
    )
    _write_record(
        tmp_path / "ADR-0004.md",
        """
        id: ADR-0004
        type: ADR
        status: Accepted
        effective_from: 2025-01-01
        autonomous: true
        """,
    )
    policy = GovernancePolicy.from_dict(
        {"max_age_days": 180, "exempt_autonomous": True}
    )
    res = evaluate_governance_policy(tmp_path, policy, as_of=date(2026, 12, 29))
    assert res.status == "warn"
    assert res.exit_code == 0
    ids = [f.record_id for f in res.findings]
    assert ids == ["ADR-0003"]


def test_load_policy_json_and_invalid_inputs(tmp_path: Path) -> None:
    p = tmp_path / "policy.json"
    p.write_text(
        json.dumps(
            {
                "policy_id": "org-default",
                "severity": "block",
                "required_fields": {"ADR": ["owners"]},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_policy(p)
    assert loaded.policy_id == "org-default"
    assert loaded.severity == "block"

    with pytest.raises(ValueError, match="severity"):
        GovernancePolicy.from_dict({"severity": "critical"})

    bad_ext = tmp_path / "policy.toml"
    bad_ext.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported policy file extension"):
        load_policy(bad_ext)


def test_cli_allow_unsigned_and_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write_record(
        tmp_path / "ADR-0005.md",
        """
        id: ADR-0005
        type: ADR
        status: Accepted
        """,
    )
    policy_path = tmp_path / "gov.json"
    policy_path.write_text(
        json.dumps({"severity": "block", "required_fields": {"ADR": ["owners"]}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BTDR_PRO_DEV_MODE", "1")
    monkeypatch.setenv(
        "BTDR_PRO_LICENSE_KEY",
        json.dumps({"customer": "t", "packages": ["governance"]}),
    )

    code = governance_main(
        ["--records-dir", str(tmp_path), "--policy", str(policy_path), "--allow-unsigned"]
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "block"
    assert payload["findings"][0]["record_id"] == "ADR-0005"


def test_governance_has_no_lifecycle_or_traceability_import_dependency() -> None:
    import btdr_pro.governance as gov

    assert hasattr(gov, "evaluate_governance_policy")
    assert hasattr(gov, "GovernancePolicy")
    assert hasattr(gov, "load_policy")

    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src_dir}
    code = (
        "import sys, btdr_pro.governance; "
        "assert 'btdr_pro.lifecycle' not in sys.modules; "
        "assert 'btdr_pro.traceability' not in sys.modules"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_policy_invalid_types_raise_type_error() -> None:
    with pytest.raises(TypeError, match="JSON/YAML object"):
        GovernancePolicy.from_dict("not-a-dict")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="required_fields"):
        GovernancePolicy.from_dict({"required_fields": []})

    with pytest.raises(TypeError, match="must be a list"):
        GovernancePolicy.from_dict({"required_fields": {"ADR": "owners"}})

    with pytest.raises(TypeError, match="allowed_statuses"):
        GovernancePolicy.from_dict({"allowed_statuses": "Accepted"})


def test_governance_license_guard_rejects_missing_license(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("BTDR_PRO_DEV_MODE", raising=False)
    monkeypatch.setenv("BTDR_PRO_ALLOW_UNSIGNED", "0")
    monkeypatch.setenv("BTDR_PRO_LICENSE_FILE", str(tmp_path / "missing.lic"))
    monkeypatch.delenv("BTDR_PRO_LICENSE_KEY", raising=False)

    with pytest.raises(LicenseError):
        require_package("governance", require_signature=True)
