# BtDR-PRO — `traceability` Package Documentation

Complete documentation for the **`traceability`** package (`Traceability & Impact`, license feature `btdr.pro.traceability`, dependency: `core`) in **BtDR-PRO**. It covers module architecture, separation from the base `btdr-framework`, and a full reference for every script in this package.

---

## 1. Overview and Role of the `traceability` Package

The `traceability` package is responsible for building, traversing, analyzing impact on, and auditing relationship coverage across BtDR records (such as `BDR`, `SDR`, `ADR`, and `TDR`). It builds on the shared core in `src/btdr_pro/core/` (`loader.py`, `graph.py`, `licensing.py`) and **does not duplicate** basic scripts from the standard `btdr-framework` (`generate_btdr_index.py`, `validate_btdr.py`), which remain open-source.

### Package Contents in `src/btdr_pro/traceability/`

| Module File | CLI Command | Primary Responsibility | Output Formats |
| --- | --- | --- | --- |
| `build_traceability_graph.py` | `btdr-pro-graph` | Builds relationship graphs with view profiles (`direct`, `systems`, `end-to-end`, `all`) and filters | `json`, `dot`, `mermaid` |
| `trace_btdr_lineage.py` | `btdr-pro-lineage` | Traces lineage and dependencies (`upstream`, `downstream`, `both`) around a selected record | `text`, `json`, `mermaid` |
| `analyze_impact.py` | `btdr-pro-impact` | Analyzes downstream impact cascades on change/retirement (`modify`, `supersede`, `deprecate`) and detects broken chains | `text`, `json`, `markdown` |
| `check_coverage_gaps.py` | `btdr-pro-coverage-gaps` | Audits relationship coverage gaps (`BDR` without `SDR`/`ADR`, `ADR` without `TDR`, retired records without a successor) | `text`, `json`, `markdown` |

---

## 2. Shared Foundation from `core`

All scripts in the `traceability` package share the same core data structures:

* **`btdr_pro.core.loader.load_btdr_records(records_dir)`** — loads and normalizes BtDR records from the source directory.
* **`btdr_pro.core.graph.build_graph_from_records(records)`** — builds a `TraceabilityGraph` object containing nodes (`GraphNode`: `id`, `record_type`, `status`, and layer/scope attributes) and edges (`GraphEdge`: `source`, `target`, `relation_type`).
* **`btdr_pro.core.licensing`** — verifies entitlements for the `traceability` package (`btdr.pro.traceability`).

---

## 3. Detailed Script Reference for `traceability`

### 3.1 `build_traceability_graph.py` (`btdr-pro-graph`)

Generates a relationship graph for the entire record set or a selected slice, combining record graph generation with view profiles, attribute filters, and exports for visualization and downstream processing.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--profile` — `direct` | `systems` | `end-to-end` | `all` (default: `all`).
* `--format` — `json` | `dot` | `mermaid` (default: `json`).
* `--types` — comma-separated list of record types (e.g., `BDR,ADR,TDR`).
* `--statuses` — comma-separated list of statuses (e.g., `Accepted,Proposed`).
* `--scope` — scope, system, or initiative filter.
* `--output` — output file path (default: `stdout`).

#### Graph Profiles

* `direct` — direct neighbor relationships only (`keep_only_direct_edges`).
* `systems` — narrowed to `system`, `component`, and `service` layers.
* `end-to-end` — full lineage path (`keep_full_lineage_edges`).
* `all` — full graph prior to applying attribute filters.

#### Usage Examples

```bash
# Export the full graph in JSON format to a file
python src/btdr_pro/traceability/build_traceability_graph.py \
  --records-dir ./records \
  --profile all \
  --format json \
  --output ./out/traceability-graph.json

# Mermaid diagram for the end-to-end profile limited to Accepted BDR and ADR records
python src/btdr_pro/traceability/build_traceability_graph.py \
  --records-dir ./records \
  --profile end-to-end \
  --types BDR,ADR \
  --statuses Accepted \
  --format mermaid
```

---

### 3.2 `trace_btdr_lineage.py` (`btdr-pro-lineage`)

Performs cycle-safe breadth-first traversal (BFS) around a single record (`--record-id`), computing hop distance (`depth`) and the relationships connecting nodes.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--record-id` *(required)* — starting record identifier (`[ROOT]`).
* `--direction` — `upstream` | `downstream` | `both` (default: `both`).
* `--max-depth` — maximum number of hops from the starting record (non-negative integer).
* `--format` — `text` | `json` | `mermaid` (default: `text`).
* `--output` — output file path (default: `stdout`).

#### Traversal Directions

* `downstream` — outgoing edges (`source -> target`): records that depend on or elaborate upon the specified record.
* `upstream` — incoming edges (`source -> target`, where `target` is the current node): parent or source records.
* `both` — full neighborhood around the record in both directions.

#### Usage Examples

```bash
# Trace downstream dependencies up to 3 hops in text format
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id ADR-014 \
  --direction downstream \
  --max-depth 3

# Mermaid diagram around a record in both directions
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id BDR-002 \
  --direction both \
  --format mermaid \
  --output ./out/bdr-002-lineage.mmd
```

---

### 3.3 `analyze_impact.py` (`btdr-pro-impact`)

Simulates the effects of modifying, superseding (`supersede`), or deprecating (`deprecate`) one or more records along the downstream dependency cascade. It also detects broken chains (`broken_chains`) when an edge points to a target node absent from the graph.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--record-id` *(required, repeatable or comma-separated)* — one or more source record identifiers.
* `--mode` — `modify` | `supersede` | `deprecate` (default: `modify`).
* `--max-depth` — maximum depth of the impact cascade.
* `--format` — `text` | `json` | `markdown` (default: `text`).
* `--output` — output file path (default: `stdout`).

#### Risk Levels and Broken Chains

* `review` — standard review of a dependent record (e.g., in `modify` mode or for items already retired).
* `high` — in `supersede` or `deprecate` mode for dependent records that do not have status `superseded`, `deprecated`, or `retired` (risk of inconsistency or orphaning).
* `broken_chains` — list of `from -> to` relationships whose target node does not appear in the loaded graph.

#### Usage Examples

```bash
# Impact analysis when deprecating two architectural decisions (Markdown report)
python src/btdr_pro/traceability/analyze_impact.py \
  --records-dir ./records \
  --record-id ADR-010,ADR-011 \
  --mode deprecate \
  --format markdown \
  --output ./out/impact-adr-010-011.md
```

---

### 3.4 `check_coverage_gaps.py` (`btdr-pro-coverage-gaps`)

Audits the graph for missing links in the decision-to-design chain and incomplete record retirements. Lets you enforce rules in CI/CD pipelines via the `--fail-on-gaps` flag.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--bdr-targets` — comma-separated required target record types for active `BDR` records (default: `SDR,ADR`).
* `--adr-targets` — comma-separated required target record types for active `ADR` records (default: `TDR`).
* `--format` — `text` | `json` | `markdown` (default: `text`).
* `--output` — output file path (default: `stdout`).
* `--fail-on-gaps` — returns exit code `1` if at least one gap is detected.

#### Checked Rules

1. `bdr_missing_downstream_coverage` *(severity: `error`)* — an active `BDR` record has no edge to all types in `--bdr-targets`.
2. `adr_missing_downstream_coverage` *(severity: `warning`)* — an active `ADR` record has no edge to all types in `--adr-targets`.
3. `retired_record_missing_successor` *(severity: `error`)* — a record with status `superseded` or `deprecated` lacks a relationship pointing to a successor (`superseded_by`, `replaced_by`, `supersedes`, or a relation containing `supersed`/`replac`).

#### Usage Examples

```bash
# Audit gaps in CI/CD and block the pipeline if any gap is found
python src/btdr_pro/traceability/check_coverage_gaps.py \
  --records-dir ./records \
  --bdr-targets SDR,ADR \
  --adr-targets TDR \
  --format markdown \
  --fail-on-gaps
```

---

## 4. Typical Workflow in the `traceability` Package

1. **Audit current state:** run `check_coverage_gaps.py --fail-on-gaps` to catch missing `BDR -> SDR/ADR` links, missing `ADR -> TDR` links, and retired records without a successor.
2. **Explore a specific decision:** use `trace_btdr_lineage.py --direction both` to see where a record originates and what builds upon it.
3. **Simulate a change before PR/RFC:** run `analyze_impact.py --mode supersede` (or `deprecate`) to assess high-risk records and potential `broken_chains`.
4. **Generate visual and data artifacts:** use `build_traceability_graph.py` (`json` for downstream scripts, `mermaid` or `dot` for documentation and reviews).
