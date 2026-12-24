#!/usr/bin/env python3
"""Graph data structures (GraphNode, GraphEdge, TraceabilityGraph) for BtDR-PRO."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

# Metadata linkage keys defined by the BtDR Framework specification.
UPSTREAM_KEYS: tuple[str, ...] = ("implements_bdr", "implements_sdr")
VERIFICATION_KEYS: tuple[str, ...] = ("validates_bdr", "validates_sdr", "validates_adr")
EVOLUTION_KEYS: tuple[str, ...] = ("supersedes", "superseded_by")


@dataclass
class GraphNode:
    """Traceability graph node representing a BtDR decision record."""

    id: str
    record_type: str
    status: str = "Draft"
    layer: str | None = None
    scope: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "record_type": self.record_type,
            "status": self.status,
            "layer": self.layer,
            "scope": self.scope,
            "metadata": dict(self.metadata),
        }


@dataclass
class GraphEdge:
    """Directed edge between two BtDR decision records."""

    source: str
    target: str
    relation_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "relation_type": self.relation_type,
        }


@dataclass
class TraceabilityGraph:
    """Dependency and lineage graph of BtDR decision records."""

    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)

    _nodes_by_id: dict[str, GraphNode] = field(default_factory=dict, init=False, repr=False)
    _out_edges: dict[str, list[GraphEdge]] = field(default_factory=dict, init=False, repr=False)
    _in_edges: dict[str, list[GraphEdge]] = field(default_factory=dict, init=False, repr=False)
    _index_dirty: bool = field(default=True, init=False, repr=False)

    def invalidate_index(self) -> None:
        self._index_dirty = True

    def _ensure_index(self) -> None:
        if not self._index_dirty:
            return
        nodes_by_id: dict[str, GraphNode] = {}
        out_edges: dict[str, list[GraphEdge]] = {}
        in_edges: dict[str, list[GraphEdge]] = {}

        for node in self.nodes:
            nodes_by_id[node.id] = node

        for edge in self.edges:
            out_edges.setdefault(edge.source, []).append(edge)
            in_edges.setdefault(edge.target, []).append(edge)

        self._nodes_by_id = nodes_by_id
        self._out_edges = out_edges
        self._in_edges = in_edges
        self._index_dirty = False

    def get_node(self, node_id: str) -> GraphNode | None:
        self._ensure_index()
        return self._nodes_by_id.get(node_id)

    def outgoing_edges(self, node_id: str) -> list[GraphEdge]:
        self._ensure_index()
        return list(self._out_edges.get(node_id, ()))

    def incoming_edges(self, node_id: str) -> list[GraphEdge]:
        self._ensure_index()
        return list(self._in_edges.get(node_id, ()))

    def evolution_edges(self) -> list[GraphEdge]:
        return [e for e in self.edges if e.relation_type in EVOLUTION_KEYS]

    def clone(self) -> TraceabilityGraph:
        cloned_nodes = [
            GraphNode(
                id=n.id,
                record_type=n.record_type,
                status=n.status,
                layer=n.layer,
                scope=n.scope,
                metadata=dict(n.metadata),
            )
            for n in self.nodes
        ]
        cloned_edges = [
            GraphEdge(source=e.source, target=e.target, relation_type=e.relation_type)
            for e in self.edges
        ]
        return TraceabilityGraph(nodes=cloned_nodes, edges=cloned_edges)

    def _prune_edges_to_existing_nodes(self) -> None:
        self._ensure_index()
        valid_ids = self._nodes_by_id
        self.edges = [
            e for e in self.edges if e.source in valid_ids and e.target in valid_ids
        ]
        self.invalidate_index()

    def keep_only_direct_edges(self) -> None:
        sdr_ids = {n.id for n in self.nodes if (n.record_type or "").upper() == "SDR"}
        self.edges = [
            e for e in self.edges if e.source not in sdr_ids and e.target not in sdr_ids
        ]
        self.invalidate_index()

    def filter_by_layers(self, allowed_layers: Iterable[str]) -> None:
        normalized_layers = {layer.strip().lower() for layer in allowed_layers if layer}
        if not normalized_layers:
            return
        self.nodes = [
            n
            for n in self.nodes
            if ((n.layer or "").lower() in normalized_layers)
            or ((n.record_type or "").lower() in normalized_layers)
        ]
        self.invalidate_index()
        self._prune_edges_to_existing_nodes()

    def keep_full_lineage_edges(self) -> None:
        self._prune_edges_to_existing_nodes()

    def filter_nodes(
        self,
        record_types: set[str] | None = None,
        statuses: set[str] | None = None,
        scope: str | None = None,
    ) -> None:
        allowed_types = {t.strip().upper() for t in record_types} if record_types else None
        allowed_statuses = {s.strip().lower() for s in statuses} if statuses else None
        scope_needle = scope.strip().lower() if scope else None

        kept: list[GraphNode] = []
        for node in self.nodes:
            if allowed_types and (node.record_type or "").upper() not in allowed_types:
                continue
            if allowed_statuses and (node.status or "").strip().lower() not in allowed_statuses:
                continue
            if scope_needle:
                haystack_items: list[str] = []
                if node.scope:
                    haystack_items.append(node.scope)
                for k in ("tags", "business_initiatives", "regulatory_refs", "domain", "system"):
                    val = node.metadata.get(k)
                    if isinstance(val, str):
                        haystack_items.append(val)
                    elif isinstance(val, (list, tuple, set)):
                        haystack_items.extend(str(x) for x in val if x is not None)
                if not any(scope_needle in item.lower() for item in haystack_items):
                    continue
            kept.append(node)

        self.nodes = kept
        self.invalidate_index()
        self._prune_edges_to_existing_nodes()


def _extract_refs(meta: dict[str, Any], key: str) -> list[str]:
    raw = meta.get(key)
    if raw is None:
        return []
    if isinstance(raw, str):
        cleaned = raw.strip()
        return [cleaned] if cleaned and cleaned.lower() != "null" else []
    if isinstance(raw, (list, tuple, set)):
        out: list[str] = []
        for item in raw:
            if item is not None:
                cleaned = str(item).strip()
                if cleaned and cleaned.lower() != "null":
                    out.append(cleaned)
        return out
    return []


def build_graph_from_records(records: Iterable[Any]) -> TraceabilityGraph:
    """Builds a TraceabilityGraph from BtDR records (objects or dicts)."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    seen_edge_keys: set[tuple[str, str, str | None]] = set()

    def _add_edge(src: str, dst: str, rel: str | None) -> None:
        key = (src, dst, rel)
        if key not in seen_edge_keys:
            seen_edge_keys.add(key)
            edges.append(GraphEdge(source=src, target=dst, relation_type=rel))

    for rec in records:
        if isinstance(rec, dict):
            rec_id = str(rec.get("id") or "").strip()
            rtype = str(rec.get("record_type") or rec.get("type") or "").upper()
            status = str(rec.get("status") or "Draft")
            layer_raw = rec.get("layer")
            layer = str(layer_raw) if layer_raw is not None else None
            scope_raw = rec.get("scope")
            scope = str(scope_raw) if scope_raw is not None else None
            raw_meta = rec.get("metadata")
            meta: dict[str, Any] = dict(raw_meta) if isinstance(raw_meta, dict) else dict(rec)
        else:
            rec_id = str(getattr(rec, "id", "")).strip()
            rtype = str(getattr(rec, "record_type", "") or "").upper()
            status = str(getattr(rec, "status", "Draft") or "Draft")
            layer_raw = getattr(rec, "layer", None)
            layer = str(layer_raw) if layer_raw is not None else None
            scope_raw = getattr(rec, "scope", None)
            scope = str(scope_raw) if scope_raw is not None else None
            raw_meta = getattr(rec, "metadata", None)
            meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}

        if not rec_id:
            continue

        nodes.append(
            GraphNode(
                id=rec_id,
                record_type=rtype,
                status=status,
                layer=layer,
                scope=scope,
                metadata=meta,
            )
        )

    for node in nodes:
        meta = node.metadata
        for key in (*UPSTREAM_KEYS, *VERIFICATION_KEYS):
            for target_id in _extract_refs(meta, key):
                _add_edge(node.id, target_id, key)

        for old_id in _extract_refs(meta, "supersedes"):
            _add_edge(node.id, old_id, "supersedes")

        for successor_id in _extract_refs(meta, "superseded_by"):
            _add_edge(node.id, successor_id, "superseded_by")

    return TraceabilityGraph(nodes=nodes, edges=edges)
