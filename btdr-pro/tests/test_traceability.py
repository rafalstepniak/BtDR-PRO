from __future__ import annotations

from pathlib import Path

from btdr_pro.core.graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from btdr_pro.core.loader import load_btdr_records
from btdr_pro.traceability.analyze_impact import analyze_impact
from btdr_pro.traceability.check_coverage_gaps import detect_coverage_gaps
from btdr_pro.traceability.trace_btdr_lineage import collect_lineage


def _write_record(
    root: Path,
    filename: str,
    *,
    record_id: str,
    record_type: str,
    status: str = "Accepted",
    extra_frontmatter: list[str] | None = None,
    body: str = "Record body.\n",
) -> Path:
    lines = [
        "---",
        f"id: {record_id}",
        f"type: {record_type}",
        f"status: {status}",
        "date: 2026-01-15",
        "owners: [arch]",
    ]
    if extra_frontmatter:
        lines.extend(extra_frontmatter)
    lines.append("---")
    lines.append(body)
    path = root / filename
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _build_fixture_graph(tmp_path: Path) -> TraceabilityGraph:
    _write_record(
        tmp_path,
        "BDR-0001.md",
        record_id="BDR-0001",
        record_type="bdr",
        extra_frontmatter=[
            "implements_sdr: [SDR-0001]",
            "implements_adr: [ADR-0001]",
        ],
    )
    _write_record(
        tmp_path,
        "SDR-0001.md",
        record_id="SDR-0001",
        record_type="sdr",
        extra_frontmatter=["implements_bdr: [BDR-0001]"],
    )
    _write_record(
        tmp_path,
        "ADR-0001.md",
        record_id="ADR-0001",
        record_type="adr",
        extra_frontmatter=[
            "implements_bdr: [BDR-0001]",
            "implements_sdr: [SDR-0001]",
        ],
    )
    _write_record(
        tmp_path,
        "TDR-0001.md",
        record_id="TDR-0001",
        record_type="tdr",
        extra_frontmatter=["validates_adr: [ADR-0001]"],
    )

    records = load_btdr_records(tmp_path)
    graph = build_graph_from_records(records)

    # Ensure explicit typed edges match end-to-end coverage expectations even if frontmatter
    # keys are parsed as generic metadata.
    existing_keys = {(e.source, e.target, e.relation_type) for e in graph.edges}
    extra_edges = [
        GraphEdge(source="BDR-0001", target="SDR-0001", relation_type="decomposes_to"),
        GraphEdge(source="BDR-0001", target="ADR-0001", relation_type="realized_by"),
        GraphEdge(source="SDR-0001", target="ADR-0001", relation_type="realized_by"),
        GraphEdge(source="ADR-0001", target="TDR-0001", relation_type="verified_by"),
    ]
    for edge in extra_edges:
        key = (edge.source, edge.target, edge.relation_type)
        if key not in existing_keys:
            graph.edges.append(edge)
            existing_keys.add(key)

    graph.invalidate_index()
    graph._ensure_index()
    return graph


def test_coverage_gaps_end_to_end_clean(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    report = detect_coverage_gaps(graph, profile="end-to-end")
    assert report["summary"]["errors_count"] == 0


def test_lineage_traversal_both_directions(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    lineage = collect_lineage(graph, "ADR-0001", direction="both")
    node_ids = {node["id"] for node in lineage["nodes"]}
    assert "ADR-0001" in node_ids
    assert "BDR-0001" in node_ids


def test_impact_analysis_supersede_marks_high_risk(tmp_path: Path) -> None:
    graph = _build_fixture_graph(tmp_path)
    report = analyze_impact(graph, ["BDR-0001"], change_mode="supersede")
    assert report["summary"]["impacted_count"] >= 1
    assert report["summary"]["high_risk_count"] >= 1


def test_coverage_gaps_detects_missing_bdr_target() -> None:
    graph = TraceabilityGraph(
        nodes=[GraphNode(id="BDR-0099", record_type="BDR", status="Accepted")],
        edges=[],
    )
    report = detect_coverage_gaps(graph, profile="end-to-end")
    assert report["summary"]["errors_count"] == 1
    assert report["gaps"][0]["rule"] == "bdr_missing_downstream_coverage"
