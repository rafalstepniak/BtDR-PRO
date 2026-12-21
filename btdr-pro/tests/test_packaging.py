from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _load_bundle_module():
    script = Path(__file__).resolve().parent.parent / "packaging" / "bundle-pro.py"
    spec = importlib.util.spec_from_file_location("bundle_pro", script)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_bundle_blocks_open_framework_prefixes(tmp_path: Path) -> None:
    bundle_pro = _load_bundle_module()
    manifest = {
        "forbidden_prefixes": ["spec/", "templates/"],
        "external_open_artifacts_policy": {"cc_by_nd_4_0_derivatives_allowed": False},
    }
    with pytest.raises(ValueError):
        bundle_pro._validate_open_artifact_guard("spec/framework-spec.md", manifest)


def test_bundle_rejects_path_traversal(tmp_path: Path) -> None:
    bundle_pro = _load_bundle_module()
    with pytest.raises(ValueError):
        bundle_pro._resolve_inside_repo(tmp_path, "../outside.txt")


def test_bundle_dry_run_exits_zero() -> None:
    bundle_pro = _load_bundle_module()
    code = bundle_pro.main(["--bundle", "traceability-pro", "--dry-run"])
    assert code == 0
