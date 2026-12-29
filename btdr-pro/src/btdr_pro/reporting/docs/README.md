# BtDR-PRO Reporting (`btdr_pro.reporting`)

Multi-profile reporting module (delivery, engineering, QA, executive, and audit) for **BtDR-PRO**. It aggregates optional, normalized input data (JSON / `dict`) from `governance`, `lifecycle`, and `traceability` into a single `ReportSummary` object (JSON + Markdown) — without mutating source files and without import coupling to sibling modules.

## Business Scope & MVP Boundaries

* **Audiences:** Delivery Leads / PMs / POs, Architects & Tech Leads, Test Managers & QA Leads, Executives & Directors, and Audit / GRC / Security (opt-in via the `audit` profile or the `--include-audit` flag).
* **Value:** One deterministic view of policy compliance (`block` / `warn` / `pass`), lifecycle signals (`stale_records`), traceability coverage gaps (`gaps`), blind spots (`sources_missing`), and remediation actions (`next_actions`).
* **Explicitly out of MVP scope:** No rule re-evaluation, no PDF/HTML rendering engine, no direct runtime imports from `btdr_pro.lifecycle` or `btdr_pro.traceability`.

## Report Profiles & Audiences

All profiles share the same core pipeline (`ReportInput` -> `build_report()` -> `ReportSummary`) and differ in section order, signal priority, and whether the audit section is rendered:

| Profile (`report_profile`) | Default Audience | Top Priority | Audit / GRC Section | Key Questions |
| :--- | :--- | :--- | :--- | :--- |
| `delivery` (default) | PM, Delivery Lead, PO | Blind spots, lineage gaps, blockers, Next Actions | Hidden (unless `--include-audit`) | Are we delivering what decisions require, and what blocks start/release? |
| `engineering` | Architects, Tech Leads | Decision debt, staleness, lineage gaps, blockers | Hidden (unless `--include-audit`) | Where has the baseline drifted from reality? |
| `qa` | Test Manager, Test Lead | TDR coverage & verification, blockers, blind spots | Hidden (unless `--include-audit`) | What lacks verification evidence or coverage? |
| `executive` | Executives, Directors | Readiness & gate summary, blind spots, blockers | Hidden (unless `--include-audit`) | Can we proceed safely, and where are the blind spots? |
| `audit` | Audit, GRC, Security | Attestation & audit trail, blockers, lineage gaps | Always visible | Do we have accountability evidence for audit and compliance? |

## Architecture & State Flow

```mermaid
stateDiagram-v2
    [*] --> empty: no sources
    empty --> block: any finding has severity == "block" (exit_code=1)
    empty --> warn: warnings (missing sources) or warn findings (exit_code=0)
    empty --> pass: sources present, no block/warn/missing warnings (exit_code=0)
    pass --> block: any finding has severity == "block" (exit_code=1)
    warn --> block: any finding has severity == "block" (exit_code=1)
```

### Module Structure

* `__init__.py` — public exports: `FindingSeverity`, `ReportFinding`, `ReportFormat`, `ReportInput`, `ReportProfile`, `ReportStatus`, `ReportSummary`, `build_report`.
* `contracts.py` — immutable input/output contracts and domain types with explicit validation (`TypeError` on invalid shapes).
* `generator.py` — pure aggregation for `governance`, `lifecycle`, and `traceability`, KPI counters, missing-source warnings, `next_actions`, and profile-aware Markdown rendering.
* `cli.py` — license-gated CLI (`require_package("reporting", require_signature=not args.allow_unsigned)`) supporting `--profile`, `--include-audit`, and `--format`.

## Data Contracts

### Input: `ReportInput`

* `governance: dict[str, Any] | None = None` — expected keys: `status`, `findings` (list of dicts with `record_id`, `rule`, `severity`, `message`, optional `owner`).
* `lifecycle: dict[str, Any] | None = None` — optional `stale_records` list (dicts with `record_id`, `age_days`, `owner`).
* `traceability: dict[str, Any] | None = None` — optional `gaps` list (dicts with `record_id` or `id`, `rule`, `severity`, `message`, `owner`).
* `profile: ReportProfile = "delivery"` — report profile (`delivery`, `engineering`, `qa`, `executive`, `audit`).
* `include_audit: bool = False` — appends the `Attestation & Audit Trail` section to non-audit profiles as well.
* `context: dict[str, Any]` — optional metadata (`initiative`, `release_ref`, `manifest_version`, `bundle_name`).

### Output: `ReportSummary`

* `status`: `"empty" | "pass" | "warn" | "block"`
* `exit_code`: `0` (`empty`, `pass`, `warn`) or `1` (`block`)
* `profile`: active `ReportProfile`
* `sources_present` / `sources_missing`
* `warnings`: explicit notices for missing sources (`Missing source: <name>`)
* `counts`: `governance_block`, `governance_warn`, `lifecycle_warn`, `traceability_gaps`
* `findings`: normalized list of `ReportFinding` objects
* `next_actions`: remediation items (`record_id`, `owner`, `action`) for `block` and `warn` entries
* `markdown`: Markdown report ordered for the selected profile

## CLI Usage

```bash
python -m btdr_pro.reporting.cli \
  --governance artifacts/governance.json \
  --lifecycle artifacts/lifecycle.json \
  --traceability artifacts/traceability.json \
  --profile qa \
  --include-audit \
  --format md \
  --allow-unsigned
```

### Exit Codes & Guardrails

* `block` (or invalid input / JSON error / missing license): exit code `1`.
* `empty` / `pass` / `warn`: exit code `0` (missing sources never mean zero risk — they always appear in `sources_missing` and `warnings`).
* Missing license with `require_signature=True` raises `LicenseError`.

## KPIs & Non-Functional Requirements (NFR)

* **Blind-spot SLA:** missing sources must not be hidden as zero risk; they always appear in `sources_missing`, `warnings`, and the `Blind Spots & Missing Sources` section.
* **Isolation:** importing `btdr_pro.reporting` in a clean subprocess must not load `btdr_pro.lifecycle` or `btdr_pro.traceability`.
* **Packaging:** `reporting-pro` bundle (`core` + `reporting`) in `packaging/build-manifest.json`, verified by `bundle-guard` and CI quality gates (`ruff`, `mypy`, `coverage`).
