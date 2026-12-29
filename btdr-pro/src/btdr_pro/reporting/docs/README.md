# BtDR-PRO Reporting (`btdr_pro.reporting`)

Executive and delivery reporting module for **BtDR-PRO**. It aggregates optional, normalized JSON/dictionary outputs from `governance`, `lifecycle`, and `traceability` into a single `ReportSummary` payload (JSON + Markdown) without mutating source artifacts or introducing runtime import coupling to sibling modules.

## Business Scope & MVP Boundaries

* **Target audience:** Executives, Portfolio/Delivery PMs, and Initiative Leads.
* **Core value:** One deterministic view of policy compliance (`block`/`warn`/`pass`), lifecycle signals (`stale`, `superseded`), and traceability coverage (`gaps`, `coverage_pct`).
* **Explicit non-goals (MVP):** No rule re-evaluation, no PDF/HTML rendering engine, no direct imports from `btdr_pro.lifecycle` or `btdr_pro.traceability`.

## Architecture & Domain State Flow

```mermaid
stateDiagram-v2
    [*] --> Empty: no inputs provided
    Empty --> Partial: 1+ source (e.g. governance only)
    Partial --> Complete: governance + lifecycle + traceability
    Complete --> Blocked: governance.status == "block" or governance_block > 0
    Partial --> Blocked: governance.status == "block" or governance_block > 0
```

### Module Layout

* `__init__.py` — Public exports: `ReportInput`, `ReportSummary`, `build_report`.
* `contracts.py` — Immutable input/output contracts with explicit type validation (`TypeError` on invalid shapes).
* `generator.py` — Pure aggregation, KPI counts, warning generation, bounded `top_findings`, and Markdown rendering.
* `cli.py` — License-gated CLI (`require_package("reporting", require_signature=not args.allow_unsigned)`).

## Data Contracts

### Input: `ReportInput`

* `governance: dict[str, Any] | None = None` — Expected keys: `status`, `findings` (list of dicts with `record_id`, `rule`, `severity`, `message`).
* `lifecycle: dict[str, Any] | None = None` — Optional non-negative integer keys: `stale_count`, `superseded_count`.
* `traceability: dict[str, Any] | None = None` — Optional non-negative integer keys: `gaps_count`, `coverage_pct`.

### Output: `ReportSummary`

* `status`: `"empty" | "partial" | "pass" | "warn" | "block"`
* `exit_code`: `0` or `1`
* `sources_present` / `sources_missing`
* `warnings`: explicit notices for missing optional sources
* `counts`: `governance_block`, `governance_warn`, `lifecycle_stale`, `lifecycle_superseded`, `traceability_gaps`, `traceability_coverage_pct`
* `top_findings`: sliced to `max_top_findings`
* `markdown`: executive Markdown report

## CLI Usage

```bash
python -m btdr_pro.reporting.cli \
  --governance artifacts/governance.json \
  --lifecycle artifacts/lifecycle.json \
  --traceability artifacts/traceability.json \
  --format md \
  --max-top-findings 10 \
  --allow-unsigned
```

### Exit Codes & Guardrails

* `block` (or invalid input / missing license): exit code `1`.
* `warn`: exit code `0` by default; exit code `1` when `--fail-on-warn` is set.
* `partial` / `empty` / `pass`: exit code `0`.
* Missing license with `require_signature=True` raises `LicenseError`.

## KPIs & Operational NFRs

* **Degradation SLA:** Missing optional inputs must degrade to `partial` / `empty` with explicit `warnings` rather than crashing.
* **Isolation NFR:** Importing `btdr_pro.reporting` in a clean subprocess must not load `btdr_pro.lifecycle` or `btdr_pro.traceability`.
* **Bundle target:** Packaged as `reporting-pro` (`core` + `reporting`) in `packaging/build-manifest.json`.
