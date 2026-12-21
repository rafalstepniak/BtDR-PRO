from __future__ import annotations

from pathlib import Path

from btdr_pro.core.graph import build_graph_from_records
from btdr_pro.core.loader import load_btdr_records
from btdr_pro.traceability.analyze_impact import analyze_impact
from btdr_pro.traceability.build_traceability_graph import filter_graph_for_profile
from btdr_pro.traceability.check_coverage_gaps import detect_coverage_gaps
from btdr_pro.traceability.trace_btdr_lineage import collect_lineage


def _build_fixture_graph(tmp_path: Path):
    (tmp_path / "BDR-0001.md").write_text(
        "---\nid: BDR-0001\ntype: bdr\nstatus: Accepted\ndate: 2026-01-01\nowners: [biz]\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "SDR-0001.md").write_text(
        "---\nid: SDR-0001\ntype: sdr\nstatus: Accepted\ndate: 2026-01-02\nowners: [sys]\nimplements_bdr: [BDR-0001]\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "ADR-0001.md").write_text(
        "---\nid: ADR-0001\ntype: adr\nstatus: Accepted\ndate: 2026-01-03\nowners: [arch]\nimplements_sdr: [SDR-0001]\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "TDR-0001.md").write_text(
        "---\nid: TDR-0001\ntype: tdr\nstatus: Accepted\ndate: 2026-01-04\nowners: [qa]\nvalidates_adr: [ADR-0001]\n---\n",
        encoding="utf-8",
    )
    return build_graph_from_records(load_btdr_records(tmp_path))


def test_direct_profile_excludes_sdr_and_tdr(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    direct = filter_graph_for_profile(graph, profile="direct")
    types = {n.record_type for n in direct.nodes}
    assert types == {"BDR", "ADR"}


def test_lineage_traces_end_to_end_and_respects_max_depth(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    full = collect_lineage(graph, record_id="BDR-0001", direction="both", max_depth=None)
    assert {n["id"] for n in full["nodes"]} == {"BDR-0001", "SDR-0001", "ADR-0001", "TDR-0001"}

    shallow = collect_lineage(graph, record_id="BDR-0001", direction="upstream", max_depth=1)
    assert {n["id"] for n in shallow["nodes"]} == {"BDR-0001", "SDR-0001"}


def test_impact_analysis_supersede_marks_high_risk(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    report = analyze_impact(graph, target_ids=["BDR-0001"], change_mode="supersede")
    assert report["summary"]["impacted_count"] == 3
    assert report["summary"]["high_risk_count"] == 3


def test_coverage_gaps_end_to_end_clean(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    report = detect_coverage_gaps(graph, profile="end-to-end")
    assert report["summary"]["errors_count"] == 0
    assert report["summary"]["warnings_count"] == 0
