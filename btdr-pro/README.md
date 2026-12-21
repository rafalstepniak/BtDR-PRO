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
