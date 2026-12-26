from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from btdr_pro.lifecycle.detect_stale_decisions import detect_stale_decisions
from btdr_pro.lifecycle.supersede_record import LifecycleTransitionError, supersede_record
from btdr_pro.lifecycle.sync_frontmatter import sync_frontmatter


def _write_record(tmp_path: Path, filename: str, content: str) -> Path:
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")
    return path


def test_supersede_record_dry_run_and_apply(tmp_path: Path) -> None:
    _write_record(
        tmp_path,
        "ADR-0001.md",
        "---\nid: ADR-0001\ntype: ADR\nstatus: Accepted\n---\n\nBody 1\n",
    )
    _write_record(
        tmp_path,
        "ADR-0002.md",
        "---\nid: ADR-0002\ntype: ADR\nstatus: Proposed\n---\n\nBody 2\n",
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


def test_supersede_rejects_invalid_transition_and_self_loop(tmp_path: Path) -> None:
    _write_record(
        tmp_path,
        "BDR-0001.md",
        "---\nid: BDR-0001\ntype: BDR\nstatus: Rejected\n---\n",
    )

    with pytest.raises(LifecycleTransitionError):
        supersede_record(tmp_path, "BDR-0001", "BDR-0002", dry_run=True)

    with pytest.raises(LifecycleTransitionError):
        supersede_record(tmp_path, "BDR-0001", "BDR-0001", dry_run=True)


def test_sync_frontmatter_normalizes_lists(tmp_path: Path) -> None:
    path = _write_record(
        tmp_path,
        "ADR-0005.md",
        "---\nid: ADR-0005\ntype: adr\nstatus: Accepted\nowners: jan\n---\n\nNotes\n",
    )

    result = sync_frontmatter(tmp_path, dry_run=False)
    assert result["changed_count"] == 1
    updated = path.read_text(encoding="utf-8")
    assert "type: ADR" in updated
    assert "  - jan" in updated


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

    default_res = detect_stale_decisions(tmp_path, max_age_days=180, as_of=date(2026, 12, 26))
    assert [r["record_id"] for r in default_res["stale_records"]] == ["ADR-OLD"]

    with_auto = detect_stale_decisions(
        tmp_path,
        max_age_days=180,
        as_of=date(2026, 12, 26),
        include_autonomous=True,
    )
    assert [r["record_id"] for r in with_auto["stale_records"]] == ["ADR-AUTO", "ADR-OLD"]
