# BtDR-PRO

Commercial governance, lifecycle auditing, and decision traceability toolkit built on the **BtDR Framework** (*Business-to-Delivery Record*).

## Overview

`btdr-pro` provides licensing enforcement, Markdown/YAML frontmatter loading, lineage graph construction, supersession auditing, impact analysis, and coverage-gap detection across the BtDR decision registries:

* **BDR** (*Business Decision Record*)
* **SDR** (*System Decision Record*)
* **ADR** (*Architectural Decision Record*)
* **TDR** (*Test Decision Record*)

Records may operate as **autonomous** decisions or participate in **direct**, **systems**, and **end-to-end** traceability profiles across *Delivery* and *Run & Evolution* lifecycles.

## Repository Layout & CI Context

The package lives under `btdr-pro/`. GitHub Actions CI runs checks with `working-directory: btdr-pro` and caches dependencies against `btdr-pro/pyproject.toml`.

## Installation

From `btdr-pro/` (Python 3.11+):

```bash
python -m pip install -e ".[dev]"
```

## CLI Entry Points

* `btdr-license` — validate license tokens/files and verify package entitlements
* `btdr-graph` — build a traceability graph from BtDR Markdown records
* `btdr-lineage` — trace upstream/downstream lineage (`text`, `json`, `mermaid`)
* `btdr-impact` — analyze downstream impact for `modify`, `supersede`, or `deprecate`
* `btdr-gaps` — detect coverage gaps across `autonomous`, `direct`, `systems`, `end-to-end`, and `custom` profiles

## Quality & CI Checks

```bash
ruff check .
mypy src tests
coverage run -m pytest
coverage report
```

## Licensing & Specification Terms

* **Package license:** Commercial proprietary software; see [LICENSE.md](LICENSE.md) for full terms, permitted use, and restrictions. Unsigned or expired licenses are rejected by default outside explicitly configured local development/test flags.
* **Specification note:** Underlying BtDR Framework specification documents (if distributed alongside this repository) carry their own publication terms independently of the commercial package license.

## Structure

```text
btdr-pro/
├── README.md
├── LICENSE.md
├── CHANGELOG.md
├── pyproject.toml
├── src/
│   └── btdr_pro/
│       ├── __init__.py
│       ├── core/
│       │   ├── __init__.py
│       │   ├── loader.py
│       │   ├── graph.py
│       │   └── licensing.py
│       ├── traceability/
│       │   ├── __init__.py
│       │   ├── analyze_impact.py
│       │   ├── build_traceability_graph.py
│       │   └── check_coverage_gaps.py
│       │   └── trace_btdr_lineage.py
│       ├── governance/
│       │   ├── __init__.py
│       │   ├── audit_governance.py
│       │   ├── check_quality_gates.py
│       │   └── generate_compliance_pack.py
│       ├── lifecycle/
│       │   ├── __init__.py
│       │   ├── supersede_record.py
│       │   ├── sync_frontmatter.py
│       │   └── detect_stale_decisions.py
│       └── reporting/
│           ├── __init__.py
│           ├── generate_dashboards.py
│           └── export_decisions.py
├── tests/
│   ├── fixtures/
│   │   ├── direct-profile/
│   │   ├── systems-profile/
│   │   └── e2e-profile/
│   ├── test_traceability.py
│   ├── test_governance.py
│   ├── test_lifecycle.py
│   └── test_reporting.py
├── docs/
│   ├── packages.md
│   ├── licensing-model.md
│   └── ci-cd-examples.md
└── packaging/
    ├── bundle-pro.py
    └── build-manifest.json
```
