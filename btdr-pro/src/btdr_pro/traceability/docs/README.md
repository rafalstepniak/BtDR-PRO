# BtDR-PRO — `traceability` Package Documentation

Complete documentation for the **`traceability`** package (`Traceability & Impact`, license feature `btdr.pro.traceability`, dependency: `core`) in **BtDR-PRO**. It covers module architecture, separation from the base `btdr-framework`, alignment with the **BtDR Framework** specification (`BDR`, `SDR`, `ADR`, `TDR`), and a reference for every script in this package.

---

## 1. Overview and Role of the `traceability` Package

The `traceability` package builds, traverses, analyzes impact on, and audits relationship coverage across BtDR records (`BDR`, `SDR`, `ADR`, `TDR`). It builds on the shared core in `src/btdr_pro/core/` (`loader.py`, `graph.py`, `licensing.py`) and **does not duplicate** basic scripts from the standard `btdr-framework` (`generate_btdr_index.py`, `validate_btdr.py`), which remain open-source.

### Package Contents in `src/btdr_pro/traceability/`

| Module File | CLI Command | Primary Responsibility | Output Formats |
| --- | --- | --- | --- |
| `build_traceability_graph.py` | `btdr-pro-graph` | Builds relationship graphs with modular profiles (`autonomous`, `direct`, `systems`, `end-to-end`, `all`) and metadata filters | `json`, `dot`, `mermaid` |
| `trace_btdr_lineage.py` | `btdr-pro-lineage` | Traces lineage and dependencies (`upstream`, `downstream`, `both`) using graph edges and node metadata *(optional/roadmap if not yet present in your checkout)* | `text`, `json`, `mermaid` |
| `analyze_impact.py` | `btdr-pro-impact` | Analyzes downstream impact cascades on change/retirement (`modify`, `supersede`, `deprecate`), excludes `Rejected`, and detects broken chains | `text`, `json`, `markdown` |
| `check_coverage_gaps.py` | `btdr-pro-coverage-gaps` | Audits relationship coverage gaps (`BDR`, `SDR`, `ADR`, `TDR`) aligned with BtDR profiles and validates successors for `Superseded` records | `text`, `json`, `markdown` |

---

## 2. Shared Foundation from `core` and BtDR Relationship Model

All scripts in the `traceability` package share the same core data structures:

* **`btdr_pro.core.loader.load_btdr_records(records_dir)`** — loads and normalizes BtDR records from the source directory.
* **`btdr_pro.core.graph.build_graph_from_records(records)`** — builds a `TraceabilityGraph` containing nodes (`GraphNode`) and edges (`GraphEdge`).
* **`btdr_pro.core.licensing`** — verifies entitlements for the `traceability` package (`btdr.pro.traceability`).

### Supported Relationships and Lifecycle (`records-attributes-spec.md` & `framework-spec.md`)

Scripts inspect both explicit graph edges (`GraphEdge`) and declarations stored in node metadata (`metadata` / `attributes`):

* **Upstream relationships (`implements_*`):** `implements_bdr` (on `SDR`/`ADR`), `implements_sdr` (on `ADR`).
* **Verification links (`validates_*`):** `validates_bdr`, `validates_sdr`, `validates_adr` (on `TDR`).
* **Evolutionary links:** `supersedes` (on the replacing record) and `superseded_by` (expected on records with status `Superseded`).
* **Lifecycle statuses:** `Draft`, `Proposed`, `Accepted`, `Rejected`, `Deprecated`, `Superseded`. `Deprecated` and `Superseded` are independent terminal states; retiring a decision as `Deprecated` does not require a successor link. Starting a new decision after retirement begins a new record lifecycle.

---

## 3. Detailed Script Reference for `traceability`

### 3.1 `build_traceability_graph.py` (`btdr-pro-graph`)

Generates a relationship graph for the entire record set or a selected slice, pruning dangling edges after filtering and producing collision-free `mermaid` node IDs (using a short SHA-256 suffix on base-name collisions).

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--profile` — `autonomous` | `direct` | `systems` | `end-to-end` | `all` (default: `all`).
* `--format` — `json` | `dot` | `mermaid` (default: `json`).
* `--types` — comma-separated list of record types (e.g., `BDR,SDR,ADR,TDR`).
* `--statuses` — comma-separated lifecycle statuses (e.g., `Draft,Proposed,Accepted,Rejected,Deprecated,Superseded`).
* `--scope` — scope filter matching `scope`, `layer`, `domain`, `system`, `tags`, `business_initiatives`, `regulatory_refs`, and `owners`.
* `--output` — output file path (default: `stdout`).

#### Graph Profiles

* `autonomous` — standalone records with no cross-record edges.
* `direct` — direct paths (`BDR`, `ADR`, `TDR`) excluding intermediate `SDR` records.
* `systems` — system-level relationships across `BDR`, `SDR`, and `ADR` without `TDR`.
* `end-to-end` — full lineage path from business intent (`BDR`) through `SDR`/`ADR` to `TDR` verification.
* `all` — full graph prior to applying additional filters.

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

Performs cycle-safe breadth-first traversal (BFS) around a single record (`--record-id`), computing hop distance (`depth`) and connecting relationships. Combines `TraceabilityGraph` edges with metadata links (`implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`) and emits collision-free `mermaid` node IDs.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--record-id` *(required)* — starting record identifier (`[ROOT]`).
* `--direction` — `upstream` | `downstream` | `both` (default: `both`).
* `--max-depth` — maximum number of hops from the starting record (non-negative integer).
* `--format` — `text` | `json` | `mermaid` (default: `text`).
* `--output` — output file path (default: `stdout`).

#### Usage Examples

```bash
# Trace downstream dependencies up to 3 hops in text format
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id ADR-0014 \
  --direction downstream \
  --max-depth 3

# Mermaid diagram around a record in both directions
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id BDR-0002 \
  --direction both \
  --format mermaid \
  --output ./out/bdr-0002-lineage.mmd
```

---

### 3.3 `analyze_impact.py` (`btdr-pro-impact`)

Simulates the effects of modifying, superseding (`supersede`), or deprecating (`deprecate`) one or more records along the downstream dependency cascade. Includes metadata-declared links (`implements_*`, `validates_*`), skips `Rejected` records, and detects `broken_chains`.

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--record-id` *(required, repeatable or comma-separated)* — one or more source record identifiers.
* `--mode` — `modify` | `supersede` | `deprecate` (default: `modify`).
* `--max-depth` — maximum depth of the impact cascade.
* `--format` — `text` | `json` | `markdown` (default: `text`).
* `--output` — output file path (default: `stdout`).

#### Risk Levels and Broken Chains

* `review` — standard review of a dependent record (e.g., in `modify` mode or for items already retired).
* `high` — in `supersede` or `deprecate` mode for active dependent records (status other than `superseded`, `deprecated`, or `retired`).
* `broken_chains` — list of `from -> to` relationships whose target node does not appear in the loaded graph.

#### Usage Examples

```bash
# Impact analysis when deprecating two architectural decisions (Markdown report)
python src/btdr_pro/traceability/analyze_impact.py \
  --records-dir ./records \
  --record-id ADR-0010,ADR-0011 \
  --mode deprecate \
  --format markdown \
  --output ./out/impact-adr-0010-0011.md
```

---

### 3.4 `check_coverage_gaps.py` (`btdr-pro-coverage-gaps`)

Audits the graph for missing links in the decision-to-design chain (`BDR`, `SDR`, `ADR`, `TDR`) and incomplete `Superseded` retirements. Aligns rules with BtDR profiles (`autonomous`, `direct`, `systems`, `end-to-end`, `custom`), honors record-level `autonomous` exemptions, and supports CI/CD enforcement via `--fail-on-gaps` and `strict_errors` (in API/library usage).

#### CLI Parameters

* `--records-dir` *(required)* — path to the directory containing BtDR records.
* `--profile` — `autonomous` | `direct` | `systems` | `end-to-end` | `custom` (default: `custom`).
* `--bdr-targets` — optional override for required `BDR` target types (e.g., `SDR,ADR`).
* `--sdr-targets` — optional override for required `SDR` target types (e.g., `ADR`).
* `--adr-targets` — optional override for required `ADR` target types (e.g., `TDR`).
* `--format` — `text` | `json` | `markdown` (default: `text`).
* `--output` — output file path (default: `stdout`).
* `--fail-on-gaps` — returns exit code `1` if at least one gap is detected.

#### Default Profile Rules

* `autonomous` — no cross-registry coverage requirements (still checks successor links on `Superseded` records).
* `direct` — `BDR` requires `ADR` (unless exempted as autonomous).
* `systems` — `BDR` requires `SDR,ADR`; `SDR` requires `ADR`.
* `end-to-end` — cascade aligned with BtDR (`BDR` -> `SDR`, `SDR` -> `ADR`, `ADR` -> `TDR`, with overrides supported), allowing autonomous records.
* `custom` — configurable defaults (e.g., `BDR` -> `SDR,ADR`, `ADR` -> `TDR` when overrides are omitted).

#### Checked Rules

1. `bdr_missing_downstream_coverage` *(severity: `error` in strict mode / profile default, `warning` when softened)* — an active `BDR` record (not `Rejected`, `Deprecated`, `Superseded`, `retired`, or `autonomous`) lacks links to all required target types.
2. `sdr_missing_downstream_coverage` *(severity: `warning`)* — an active `SDR` record lacks links to all required target types.
3. `adr_missing_downstream_coverage` *(severity: `warning`)* — an active `ADR` record lacks links to all required target types.
4. `superseded_record_missing_successor` *(severity: `warning`)* — a record with status `Superseded` lacks a successor relationship (`superseded_by`, `replaced_by`, `supersedes`) or equivalent metadata entry. `Deprecated` is treated as a terminal retirement without requiring a successor.

#### Usage Examples

```bash
# Audit gaps for the end-to-end profile in CI/CD and block the pipeline if any gap is found
python src/btdr_pro/traceability/check_coverage_gaps.py \
  --records-dir ./records \
  --profile end-to-end \
  --format markdown \
  --fail-on-gaps
```

---

## 4. Typical Workflow in the `traceability` Package

1. **Audit current state:** run `check_coverage_gaps.py --profile end-to-end --fail-on-gaps` to catch missing links and `Superseded` records without a successor.
2. **Explore a specific decision:** use `trace_btdr_lineage.py --direction both` (when enabled) to see where a record originates and what builds upon it.
3. **Simulate a change before PR/RFC:** run `analyze_impact.py --mode supersede` (or `deprecate`) to assess high-risk records and potential `broken_chains`.
4. **Generate visual and data artifacts:** use `build_traceability_graph.py` with your target profile (`json` for downstream scripts, `mermaid` or `dot` for documentation and reviews).
