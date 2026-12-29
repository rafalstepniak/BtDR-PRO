from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.reporting import ReportInput, build_report
from btdr_pro.reporting.cli import main as reporting_main


def test_build_report_empty_input() -> None:
    summary = build_report(ReportInput())
    assert summary.status == "empty"
    assert summary.exit_code == 0
    assert summary.sources_present == []
    assert summary.sources_missing == ["governance", "lifecycle", "traceability"]
    assert summary.findings == []
    assert summary.next_actions == []


def test_build_report_partial_and_block() -> None:
    summary = build_report(
        ReportInput(
            governance={
                "status": "block",
                "findings": [
                    {
                        "record_id": "ADR-0001",
                        "rule": "required_field:owners",
                        "severity": "block",
                        "owner": "arch",
                        "message": "Missing owners",
                    }
                ],
            }
        )
    )
    assert summary.status == "block"
    assert summary.exit_code == 1
    assert summary.counts["governance_block"] == 1
    assert len(summary.warnings) == 2
    assert "ADR-0001" in summary.markdown
    assert summary.next_actions == [
        {
            "record_id": "ADR-0001",
            "owner": "arch",
            "action": "required_field:owners: Missing owners",
        }
    ]


def test_build_report_invalid_types_raise_type_error() -> None:
    with pytest.raises(TypeError, match="governance must be a dict"):
        ReportInput(governance="bad")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="governance.findings must be a list"):
        build_report(ReportInput(governance={"findings": "bad"}))

    with pytest.raises(TypeError, match="governance.findings items must be dicts"):
        build_report(ReportInput(governance={"findings": ["bad"]}))

    with pytest.raises(TypeError, match="lifecycle.stale_records must be a list"):
        build_report(ReportInput(lifecycle={"stale_records": "bad"}))

    with pytest.raises(TypeError, match="traceability.gaps must be a list"):
        build_report(ReportInput(traceability={"gaps": "bad"}))


@pytest.mark.parametrize("profile", ["delivery", "engineering", "qa", "executive", "audit"])
def test_build_report_profiles_and_include_audit(profile: str) -> None:
    summary = build_report(
        ReportInput(
            governance={
                "status": "warn",
                "findings": [
                    {
                        "record_id": "ADR-0010",
                        "rule": "max_age_days",
                        "severity": "warn",
                        "owner": "arch",
                        "message": "Review due",
                    }
                ],
            },
            profile=profile,  # type: ignore[arg-type]
            include_audit=True,
        )
    )
    assert summary.profile == profile
    assert f"Profile: `{profile}`" in summary.markdown
    assert "## Attestation & Audit Trail" in summary.markdown
    assert summary.next_actions == [
        {"record_id": "ADR-0010", "owner": "arch", "action": "max_age_days: Review due"}
    ]


def test_build_report_aggregates_all_sources_and_renders_sections() -> None:
    summary = build_report(
        ReportInput(
            governance={
                "findings": [
                    {
                        "record_id": "ADR-0001",
                        "rule": "required_field:owners",
                        "severity": "warn",
                        "owner": "arch",
                        "message": "Missing owners",
                    }
                ]
            },
            lifecycle={
                "stale_records": [
                    {"record_id": "ADR-0002", "age_days": 400, "owner": "lead"}
                ]
            },
            traceability={
                "gaps": [
                    {
                        "record_id": "TDR-0003",
                        "rule": "missing_adr",
                        "severity": "warn",
                        "owner": "qa",
                        "message": "No ADR",
                    }
                ]
            },
            profile="qa",
            include_audit=True,
            context={"initiative": "core-v1", "manifest_version": "0.1.0-alpha"},
        )
    )

    assert summary.status == "warn"
    assert summary.exit_code == 0
    assert summary.sources_missing == []
    assert summary.counts == {
        "governance_block": 0,
        "governance_warn": 1,
        "lifecycle_warn": 1,
        "traceability_gaps": 1,
    }
    assert "## Attestation & Audit Trail" in summary.markdown
    assert "## TDR Verification & Coverage" in summary.markdown
    assert "core-v1" in summary.markdown
    assert len(summary.next_actions) == 3


def test_cli_json_and_markdown_output_allow_unsigned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gov_file = tmp_path / "gov.json"
    gov_file.write_text(
        json.dumps({"status": "pass", "findings": []}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BTDR_PRO_DEV_MODE", "1")
    monkeypatch.setenv(
        "BTDR_PRO_LICENSE_KEY",
        json.dumps({"customer": "t", "packages": ["reporting"]}),
    )

    code_md = reporting_main(
        [
            "--governance",
            str(gov_file),
            "--profile",
            "qa",
            "--include-audit",
            "--format",
            "md",
            "--allow-unsigned",
        ]
    )

