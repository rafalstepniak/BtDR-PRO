# BtDR-PRO — `core` Modules Documentation (`loader.py`, `graph.py`)

Complete documentation for the record loading and graph construction modules in the **`core`** layer (`src/btdr_pro/core/`) of **BtDR-PRO**. It covers the responsibilities of `loader.py` and `graph.py`, alignment with **BtDR Framework** attributes and lifecycle states (`BDR`, `SDR`, `ADR`, `TDR`), and integration with higher-layer packages such as `traceability` and future **BtDR-PRO** packages.

---

## 1. Overview and Role of the Modules in `src/btdr_pro/core/`

`loader.py` and `graph.py` form the shared data and graph foundation across **BtDR-PRO**. They provide consistent parsing and normalization of decision records (`BDR`, `SDR`, `ADR`, `TDR`) alongside dependency graph construction and filtering without duplicating low-level logic in individual feature scripts.

### Overview of Documented Modules in `src/btdr_pro/core/`

| Module File | Primary Responsibility | Key Types & Functions | Input Formats / Dependencies |
| --- | --- | --- | --- |
| `loader.py` | Loads, parses, and normalizes BtDR decision records from a source directory | `BtdrRecord`, `parse_record_file`, `load_btdr_records` | `.md`, `.markdown` (YAML frontmatter), `.yaml`, `.yml`, `.json` |
| `graph.py` | Builds dependency and lineage graphs (`TraceabilityGraph`), filtering, and cloning | `GraphNode`, `GraphEdge`, `TraceabilityGraph`, `build_graph_from_records` | Records (`BtdrRecord` or dicts), BtDR attributes and linkage fields |

---

## 2. Alignment with the BtDR Framework Specification

Both modules reflect the data model and lifecycle conventions defined by the **BtDR Framework** (`framework-spec.md`, `records-attributes-spec.md`, `bdr-spec.md`, `sdr-spec.md`, `adr-spec.md`, `tdr-spec.md`):

* **Decision registries:** `BDR` (*Business Decision Record*), `SDR` (*System Decision Record*), `ADR` (*Architectural Decision Record*), `TDR` (*Test Decision Record*).
* **Lifecycle statuses:** `Draft`, `Proposed`, `Accepted`, `Rejected`, `Deprecated`, `Superseded` (with case-insensitive normalization).
* **Core and temporal attributes:** `id`, `type`, `title`, `status`, `date`, `effective_from`, `owners`, `scope`, `layer`, and `tags`.
* **Linkage and evolution fields:** `implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`, `supersedes`, `superseded_by`, `business_initiatives`, and `regulatory_refs`.

---

## 3. Detailed Reference for `core` Modules

### 3.1 `loader.py`

Discovers record files in a directory (recursively or flat), parses their content, and normalizes metadata fields and types into `BtdrRecord` instances.

#### Key Components

* **`BtdrRecord`** — represents a single decision record (`id`, `record_type`, `title`, `status`, `date`, `effective_from`, `owners`, `scope`, `layer`, `source_path`, `body`, `metadata`) with a `to_dict()` helper.
* **`parse_record_file(file_path)`** — parses `.md`/`.markdown` files with YAML frontmatter (`--- ... ---`), `.yaml`/`.yml` files, and `.json` files; infers record type from `type`/`record_type` or ID/filename prefixes and assigns a default layer (`business`, `system`, `architecture`, `verification`) when omitted.
* **`load_btdr_records(records_dir, recursive=True)`** — verifies directory existence and type (`FileNotFoundError`, `NotADirectoryError`), skips hidden dotfiles (`.`) and `readme*` files, and returns records sorted by `id`.

#### Usage Examples

```python
from pathlib import Path
from btdr_pro.core.loader import load_btdr_records, parse_record_file

# Load all records from a directory tree
records = load_btdr_records(Path("./records"), recursive=True)
for rec in records:
    print(rec.id, rec.record_type, rec.status, rec.effective_from)

# Parse a single record file
single = parse_record_file(Path("./records/adr/ADR-0001-event-bus.md"))
```

---

### 3.2 `graph.py`

Defines the graph structures and constructs a `TraceabilityGraph` from records produced by `loader.py` (or compatible record objects and dictionaries).

#### Key Components

* **`GraphNode`** — graph node (`id`, `record_type`, `status`, `layer`, `scope`, `metadata`) with `to_dict()` serialization.
* **`GraphEdge`** — directed edge (`source`, `target`, `relation_type`) with `to_dict()` serialization.
* **`TraceabilityGraph`** — holds `nodes` and `edges` and supports non-destructive filtering after calling `clone()`:
  * `clone()` — copies nodes, edges, and node metadata dictionaries.
  * `keep_only_direct_edges()` — removes edges traversing `SDR` nodes.
  * `filter_by_layers(allowed_layers)` — restricts nodes to matching layers or record types and prunes dangling edges.
  * `keep_full_lineage_edges()` — retains all edges connecting remaining nodes.
  * `filter_nodes(record_types=None, statuses=None, scope=None)` — filters nodes by record type, case-insensitive status, and scope/initiative/regulatory ref/tag, pruning edges to removed nodes.
* **`build_graph_from_records(records)`** — creates deduplicated `GraphNode` and `GraphEdge` entries from `implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`, `supersedes`, and `superseded_by`.

#### Usage Examples

```python
from btdr_pro.core.graph import build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

records = load_btdr_records("./records")
graph = build_graph_from_records(records)

# Create a filtered copy of the graph for Accepted decisions
subset = graph.clone()
subset.filter_nodes(record_types={"BDR", "ADR"}, statuses={"Accepted"})
print("Nodes:", len(subset.nodes), "Edges:", len(subset.edges))
```

---

## 4. Integration with BtDR-PRO Packages and Workflows

The `core` layer (`loader.py`, `graph.py`) provides shared, standardized data and graph types (`BtdrRecord`, `GraphNode`, `GraphEdge`, `TraceabilityGraph`) so additional **BtDR-PRO** packages do not duplicate file parsing or base graph construction:

1. **Load records (`loader.py`):** `load_btdr_records(records_dir)` provides normalized `BtdrRecord` objects from Markdown YAML frontmatter or JSON/YAML files.
2. **Build graph (`graph.py`):** `build_graph_from_records(records)` converts records and their linkage fields into a `TraceabilityGraph`.
3. **Integration with `traceability`:** `build_traceability_graph.py`, `trace_btdr_lineage.py`, `analyze_impact.py`, and `check_coverage_gaps.py` build on `TraceabilityGraph` for profile views, lineage tracing, impact cascades, and coverage gap audits.
4. **Extensibility for future BtDR-PRO packages:** the same `core` models can support future commercial packages and automations—such as governance and policy compliance (`governance`), lifecycle and effective-date controls (`lifecycle`), reporting, and CI/CD or AI tooling integrations.
