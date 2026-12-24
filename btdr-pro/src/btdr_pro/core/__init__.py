"""Core loading, graph, licensing, and lightweight session helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .graph import GraphEdge, GraphNode, TraceabilityGraph, build_graph_from_records
from .licensing import LicenseError, LicenseInfo, has_package, load_license, require_package
from .loader import (
    BtdrRecord,
    audit_supersession_consistency,
    load_btdr_records,
    parse_record_file,
)


@dataclass(frozen=True)
class BtdrSession:
    license_info: LicenseInfo
    records: list[BtdrRecord]
    graph: TraceabilityGraph

    def clone_graph(self) -> TraceabilityGraph:
        return self.graph.clone()


def open_session(
    records_dir: Path | str,
    package: str = "core",
    *,
    recursive: bool = True,
    require_signature: bool = True,
    now: datetime | None = None,
) -> BtdrSession:
    info = require_package(package, require_signature=require_signature, now=now)
    records = load_btdr_records(Path(records_dir), recursive=recursive)
    graph = build_graph_from_records(records)
    return BtdrSession(license_info=info, records=records, graph=graph)


__all__ = [
    "BtdrRecord",
    "BtdrSession",
    "GraphEdge",
    "GraphNode",
    "LicenseError",
    "LicenseInfo",
    "TraceabilityGraph",
    "audit_supersession_consistency",
    "build_graph_from_records",
    "has_package",
    "load_btdr_records",
    "load_license",
    "open_session",
    "parse_record_file",
    "require_package",
]
