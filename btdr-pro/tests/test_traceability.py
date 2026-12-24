from __future__ import annotations

import pytest

from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph
from btdr_pro.traceability.check_coverage_gaps import detect_coverage_gaps, format_report


def _graph(nodes: list[GraphNode], edges: list[GraphEdge] | None = None) -> TraceabilityGraph:
    return TraceabilityGraph(nodes=nodes, edges=edges or [])


@pytest.mark.parametrize("record_type", ["BDR", "SDR", "ADR", "TDR"])
def test_autonomous_profile_allows_standalone_records(record_type: str) -> None:
    graph = _graph(
        [GraphNode(id=f"{record_type}-0001", record_type=record_type, status="Accepted")]
    )
    report = detect_coverage_gaps(graph, profile="autonomous")
    assert report["summary"]["gaps_count"] == 0
    assert report["summary"]["errors_count"] == 0


def test_record_level_autonomous_flag_exempts_from_profile_gaps() -> None:
    graph = _graph(
        [
            GraphNode(
                id="ADR-0010",
                record_type="ADR",
                status="Accepted",
                metadata={"autonomous": True},
            ),
            GraphNode(
                id="BDR-0010",
                record_type="BDR",
                status="Accepted",
                metadata={"autonomous": "true"},
            ),
        ]
    )
    report = detect_coverage_gaps(graph, profile="end-to-end", strict_errors=True)
    assert report["summary"]["gaps_count"] == 0
    assert report["summary"]["errors_count"] == 0


def test_incremental_adoption_adr_then_tdr_and_bdr() -> None:
    # Etap 1: w organizacji są tylko ADR-y
    adr_only = _graph([GraphNode(id="ADR-0001", record_type="ADR", status="Accepted")])
    report_step1 = detect_coverage_gaps(adr_only, profile="autonomous")
    assert report_step1["summary"]["errors_count"] == 0

    # Etap 2: dołączamy TDR z powiązaniem validates_adr
    with_tdr = _graph(
        [
            GraphNode(id="ADR-0001", record_type="ADR", status="Accepted"),
            GraphNode(
                id="TDR-0001",
                record_type="TDR",
                status="Accepted",
                metadata={"validates_adr": ["ADR-0001"]},
            ),
        ]
    )
    report_step2 = detect_coverage_gaps(
        with_tdr,
        profile="custom",
        require_bdr_targets=set(),
        require_adr_targets={"TDR"},
    )
    assert report_step2["summary"]["gaps_count"] == 0

    # Etap 3: dołączamy BDR -> ADR bez wymuszania SDR
    with_bdr = _graph(
        [
            GraphNode(id="BDR-0001", record_type="BDR", status="Accepted"),
            GraphNode(
                id="ADR-0001",
                record_type="ADR",
                status="Accepted",
                metadata={"implements_bdr": ["BDR-0001"]},
            ),
        ]
    )
    report_step3 = detect_coverage_gaps(with_bdr, profile="direct")
    assert report_step3["summary"]["gaps_count"] == 0


def test_strict_errors_controls_bdr_severity() -> None:
    graph = _graph([GraphNode(id="BDR-0002", record_type="BDR", status="Accepted")])

    soft_report = detect_coverage_gaps(graph, profile="direct", strict_errors=False)
    assert soft_report["summary"]["errors_count"] == 0
    assert soft_report["summary"]["warnings_count"] == 1

    strict_report = detect_coverage_gaps(graph, profile="direct", strict_errors=True)
    assert strict_report["summary"]["errors_count"] == 1
    assert strict_report["summary"]["warnings_count"] == 0


def test_rejected_and_deprecated_do_not_trigger_coverage_errors() -> None:
    graph = _graph(
        [
            GraphNode(id="BDR-0003", record_type="BDR", status="Rejected"),
            GraphNode(id="ADR-0003", record_type="ADR", status="Deprecated"),
        ]
    )
    report = detect_coverage_gaps(graph, profile="end-to-end", strict_errors=True)
    assert report["summary"]["errors_count"] == 0


def test_superseded_without_successor_warns_and_format_renders() -> None:
    graph = _graph([GraphNode(id="ADR-0004", record_type="ADR", status="Superseded")])
    report = detect_coverage_gaps(graph, profile="autonomous")
    assert report["summary"]["warnings_count"] == 1
    assert report["gaps"][0]["rule"] == "superseded_record_missing_successor"

    md = format_report(report, "markdown")
    assert "superseded_record_missing_successor" in md
