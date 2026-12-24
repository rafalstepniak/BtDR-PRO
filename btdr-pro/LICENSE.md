# BtDR-PRO Commercial License Notice

Copyright (c) 2026 Rafał Stępniak. All rights reserved.

This software package (`btdr-pro`), including its source code, modular add-ons, CLI entry points, packaging scripts, and associated commercial documentation, is proprietary commercial software. Access to, installation of, and execution of this package require a valid license grant, subscription, or written agreement issued by the licensor (Rafał Stępniak, or a designated successor/entity).

## 1. Modular Licensing & Entitlements

Licenses for **BtDR-PRO** may be issued for a single module, a custom bundle of selected modules, or the full PRO suite, subject to the entitlements encoded in the license grant or verified license token:

* `core` (`btdr_pro.core`) — foundational loading (`loader.py`), graph structures (`graph.py`), and license enforcement (`licensing.py`).
* `traceability` (`btdr_pro.traceability`) — impact analysis (`analyze_impact.py`), traceability graph construction (`build_traceability_graph.py`), and coverage-gap detection (`check_coverage_gaps.py`).
* `governance` (`btdr_pro.governance`) — governance auditing (`audit_governance.py`), quality gates (`check_quality_gates.py`), and compliance pack generation (`generate_compliance_pack.py`).
* `lifecycle` (`btdr_pro.lifecycle`) — record supersession (`supersede_record.py`), frontmatter synchronization (`sync_frontmatter.py`), and stale decision detection (`detect_stale_decisions.py`).
* `reporting` (`btdr_pro.reporting`) — dashboard generation (`generate_dashboards.py`) and decision exports (`export_decisions.py`).
* Additional modules, bundles, or commercial aliases (such as analytical entitlements mapped onto `traceability` / `governance` / `lifecycle`) apply only when explicitly listed in the license agreement or token payload.

## 2. Permitted Use

* Evaluation, development, CI/CD, or production use is permitted strictly for the licensed module(s), seat/environment limits, and validity period defined in your executed license agreement or verified license token.
* Unlicensed modules, as well as unsigned, expired, or tampered licenses, are rejected by default outside explicitly configured local development or test flags.

## 3. Restrictions

* You may not redistribute, sublicense, sell, rent, lease, publish, or make this package—or any licensed or unlicensed module within it—available to third parties without prior written authorization from the licensor.
* You may not reverse engineer, bypass, or disable module entitlement or licensing controls except to the limited extent explicitly permitted by applicable mandatory law.
* You may not remove, alter, or obscure copyright, attribution, or license notices.

## 4. Warranty Disclaimer & Liability

* Except as expressly stated in a signed commercial agreement, the software is provided "as is", without warranties of any kind, whether express, implied, or statutory.
* To the maximum extent permitted by applicable law, the licensor shall not be liable for indirect, incidental, special, consequential, or punitive damages, or loss of profits, revenue, or data.

## 5. Framework Specification Note

* Normative BtDR Framework specification documents (such as `framework-spec.md` and `records-attributes-spec.md`, if distributed alongside this repository) remain governed by their own stated terms (e.g., CC BY-ND 4.0 where specified), independently of this commercial software license.
