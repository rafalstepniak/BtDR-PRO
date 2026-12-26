from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from btdr_pro.lifecycle.detect_stale_decisions import detect_stale_decisions
from btdr_pro.lifecycle.detect_stale_decisions import main as stale_main
from btdr_pro.lifecycle.supersede_record import (
    LifecycleTransitionError,
    supersede_record,
)
from btdr_pro.lifecycle.supersede_record import main as supersede_main
from btdr_pro.lifecycle.sync_frontmatter import main as sync_main
from btdr_pro.lifecycle.sync_frontmatter import sync_frontmatter


def _write_record(tmp_path: Path, filename: str, content: str) -> Path:
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")
    return path


def test_supersede_record_dry_run_apply_and_idempotency(tmp_path: Path) -> None:
    _write_record(
        tmp_path,
        "ADR-0001.md",
        "---\nid: ADR-0001\ntype: ADR\nstatus: Accepted\n---\n\n## Context\nKeep me.\n",
    )
    _write_record(
        tmp_path,
        "ADR-0002.md",
        "---\nid: ADR-0002\ntype: ADR\nstatus: Proposed\n---\n\n## Decision\nNew.\n",
    )

    preview = supersede_record(tmp_path, "ADR-0001", "ADR-0002", dry_run=True)
    assert preview["dry_run"] is True
    assert len(preview["updated_files"]) == 2
    assert "status: Accepted" in (tmp_path / "ADR-0001.md").read_text(encoding="utf-8")

    applied = supersede_record(tmp_path, "ADR-0001", "ADR-0002", dry_run=False)
    assert applied["new_status"] == "Superseded"
    src_text = (tmp_path / "ADR-0001.md").read_text(encoding="utf-8")
    succ_text = (tmp_path / "ADR-0002.md").read_text(encoding="utf-8")
    assert "status: Superseded" in src_text
    assert "ADR-0002" in src_text
    assert "ADR-0001" in succ_text
    assert "Keep me." in src_text

    rerun = supersede_record(tmp_path, "ADR-0001", "ADR-0002", dry_run=False)
    assert rerun["updated_files"] == []


def test_supersede_blocks_deprecated_rejected_and_self_loop(tmp_path: Path) -> None:
    _write_record(
        tmp_path,
        "BDR-0001.md",
        "---\nid: BDR-0001\ntype: BDR\nstatus: Rejected\n---\n",
    )
    _write_record(
        tmp_path,
        "ADR-0003.md",
        "---\nid: ADR-0003\ntype: ADR\nstatus: Deprecated\n---\n",
    )

    with pytest.raises(LifecycleTransitionError):
        supersede_record(tmp_path, "BDR-0001", "ADR-0002", dry_run=True)

    with pytest.raises(LifecycleTransitionError):
        supersede_record(tmp_path, "ADR-0003", "ADR-0004", dry_run=True)

    with pytest.raises(LifecycleTransitionError):
        supersede_record(tmp_path, "BDR-0001", "BDR-0001", dry_run=True)


def test_supersede_missing_source_and_require_successor(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        supersede_record(tmp_path, "ADR-9999", "ADR-0002", dry_run=True)

    _write_record(
        tmp_path,
        "ADR-0001.md",
        "---\nid: ADR-0001\ntype: ADR\nstatus: Accepted\n---\n",
    )
    with pytest.raises(FileNotFoundError):
        supersede_record(
            tmp_path,
            "ADR-0001",
            "ADR-0099",
            dry_run=True,
            require_successor_exists=True,
        )


def test_sync_frontmatter_normalizes_lists_and_quotes_colons(tmp_path: Path) -> None:
    path = _write_record(
        tmp_path,
        "ADR-0005.md",
        (
            "---\n"
            "id: ADR-0005\n"
            "type: adr\n"
            "title: API: v2 migration\n"
            "status: Accepted\n"
            "owners: jan\n"
            "tags: [core, api]\n"
            "---\n\n"
            "Notes\n"
        ),
    )

    result = sync_frontmatter(tmp_path, dry_run=False)
    assert result["changed_count"] == 1
    updated = path.read_text(encoding="utf-8")
    assert "type: ADR" in updated
    assert 'title: "API: v2 migration"' in updated
    assert "  - jan" in updated
    assert "  - core" in updated
    assert "  - api" in updated


def test_detect_stale_decisions_respects_terminal_and_autonomous(tmp_path: Path) -> None:
    _write_record(
        tmp_path,
        "ADR-OLD.md",
        "---\nid: ADR-OLD\ntype: ADR\nstatus: Accepted\neffective_from: 2024-01-01\n---\n",
    )
    _write_record(
        tmp_path,
        "ADR-AUTO.md",
        "---\nid: ADR-AUTO\ntype: ADR\nstatus: Accepted\neffective_from: 2024-01-01\nautonomous: true\n---\n",
    )
    _write_record(
        tmp_path,
        "ADR-RET.md",
        "---\nid: ADR-RET\ntype: ADR\nstatus: Deprecated\neffective_from: 2024-01-01\n---\n",
    )
    _write_record(
        tmp_path,
        "ADR-BADDATE.md",
        "---\nid: ADR-BADDATE\ntype: ADR\nstatus: Accepted\neffective_from: invalid-date\n---\n",
    )

    default_res = detect_stale_decisions(tmp_path, max_age_days=180, as_of=date(2026, 12, 26))
    assert [r["record_id"] for r in default_res["stale_records"]] == ["ADR-OLD"]

    with_auto = detect_stale_decisions(
        tmp_path,
        max_age_days=180,
        as_of=date(2026, 12, 26),
        include_autonomous=True,
    )
    assert [r["record_id"] for r in with_auto["stale_records"]] == ["ADR-AUTO", "ADR-OLD"]


def test_detect_stale_rejects_negative_max_age(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        detect_stale_decisions(tmp_path, max_age_days=-1, as_of=date(2026, 12, 26))


def test_cli_allow_unsigned_smoke(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.dumps(
        {
            "customer": "dev-smoke",
            "features": ["btdr.pro.core", "btdr.pro.lifecycle"],
            "packages": ["core", "lifecycle"],
            "expires_at": "2099-12-31",
        }
    )
    monkeypatch.setenv("BTDR_PRO_LICENSE_KEY", payload)
    _write_record(
        tmp_path,
        "ADR-0001.md",
        "---\nid: ADR-0001\ntype: ADR\nstatus: Accepted\neffective_from: 2020-01-01\n---\n",
    )

    assert sync_main(["--records-dir", str(tmp_path), "--allow-unsigned"]) == 0
    assert (
        stale_main(
            [
                "--records-dir",
                str(tmp_path),
                "--as-of",
                "2026-12-26",
                "--allow-unsigned",
            ]
        )
        == 0
    )
    assert (
        supersede_main(
            [
                "--records-dir",
                str(tmp_path),
                "--record-id",
                "ADR-0001",
                "--successor-id",
                "ADR-0002",
                "--allow-unsigned",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert '"stale_count": 1' in out
    assert '"new_status": "Superseded"' in out
