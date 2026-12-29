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


def test_build_report_invalid_types_raise_type_error() -> None:
    with pytest.raises(TypeError, match="governance must be a dict"):
        ReportInput(governance="bad")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="governance.findings must be a list"):
        build_report(ReportInput(governance={"findings": "bad"}))


def test_cli_markdown_output_allow_unsigned(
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

    code = reporting_main(["--governance", str(gov_file), "--format", "md", "--allow-unsigned"])
    assert code == 0
    out = capsys.readouterr().out
    assert "# BtDR Executive & Delivery Report" in out


def test_reporting_license_guard_rejects_missing_license(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("BTDR_PRO_DEV_MODE", raising=False)
    monkeypatch.setenv("BTDR_PRO_ALLOW_UNSIGNED", "0")
    monkeypatch.setenv("BTDR_PRO_LICENSE_FILE", str(tmp_path / "missing.lic"))
    monkeypatch.delenv("BTDR_PRO_LICENSE_KEY", raising=False)

    with pytest.raises(LicenseError):
        require_package("reporting", require_signature=True)


def test_reporting_import_isolation_in_subprocess() -> None:
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src_dir}
    code = (
        "import sys, btdr_pro.reporting; "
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
