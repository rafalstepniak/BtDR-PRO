from __future__ import annotations

import importlib.util
import json
import tarfile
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
    for bundle in (
        "traceability-pro",
        "lifecycle-pro",
        "governance-pro",
        "reporting-pro",
    ):
        code = bundle_pro.main(["--bundle", bundle, "--dry-run"])
        assert code == 0


def test_bundle_assembles_reporting_archive_without_forbidden_paths(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    manifest_path = repo_root / "packaging" / "build-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    bundle_pro = _load_bundle_module()

    bundle_slug, selected_packages, include_docs = bundle_pro.resolve_selection(
        manifest=manifest,
        bundle_name="reporting-pro",
        raw_packages=None,
    )
    files = bundle_pro.collect_files(
        repo_root=repo_root,
        manifest=manifest,
        selected_packages=selected_packages,
        include_docs=include_docs,
        include_tests=False,
    )
    archive_path = bundle_pro.build_bundle(
        repo_root=repo_root,
        manifest=manifest,
        bundle_slug=bundle_slug,
        selected_packages=selected_packages,
        files=files,
        output_dir=tmp_path,
        archive_format="gztar",
        dry_run=False,
    )

    assert archive_path.is_file()
    with tarfile.open(archive_path, "r:gz") as tf:
        names = tf.getnames()

    assert any("btdr_pro/reporting/__init__.py" in name for name in names)
    assert not any("tests/" in name or "__pycache__" in name for name in names)
