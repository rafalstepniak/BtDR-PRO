from __future__ import annotations

import json
from pathlib import Path

import pytest

from btdr_pro.core.licensing import LicenseError, require_package
from btdr_pro.lifecycle.sync_frontmatter import main as sync_main


def _write_minimal_record(tmp_path: Path) -> None:
    (tmp_path / "ADR-0001.md").write_text(
        "---\nid: ADR-0001\ntype: ADR\nstatus: Accepted\n---\n",
        encoding="utf-8",
    )


def test_missing_license_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BTDR_PRO_LICENSE_KEY", raising=False)
    monkeypatch.delenv("BTDR_PRO_LICENSE_FILE", raising=False)
    _write_minimal_record(tmp_path)

    exit_code = sync_main(["--records-dir", str(tmp_path), "--allow-unsigned"])
    assert exit_code == 1


@pytest.mark.parametrize(
    "bad_payload",
    [
        "not-json-at-all",
        "{broken-json",
        json.dumps({"customer": "acme", "packages": ["traceability"], "expires_at": "2099-12-31"}),
        json.dumps({"customer": "acme", "packages": ["lifecycle"], "expires_at": "2020-01-01"}),
    ],
)
def test_invalid_or_insufficient_license_is_rejected(
    bad_payload: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BTDR_PRO_LICENSE_KEY", bad_payload)
    monkeypatch.delenv("BTDR_PRO_LICENSE_FILE", raising=False)

    with pytest.raises(LicenseError):
        require_package("lifecycle", require_signature=False)
