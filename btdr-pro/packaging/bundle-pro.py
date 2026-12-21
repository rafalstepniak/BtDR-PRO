#!/usr/bin/env python3
"""Assembles BtDR-PRO distribution bundles based on packaging/build-manifest.json."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

_SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    with manifest_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Manifest root must be a JSON object.")
    return data


def _sanitize_slug(slug: str) -> str:
    cleaned = slug.strip()
    if not _SAFE_SLUG_RE.match(cleaned):
        raise ValueError(f"Unsafe or invalid bundle slug: '{slug}'")
    return cleaned


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _matches_any_glob(rel_posix: str, patterns: list[str]) -> bool:
    path_obj = PurePosixPath(rel_posix)
    for pattern in patterns:
        norm = pattern.strip()
        if not norm:
            continue
        if path_obj.match(norm):
            return True
        if norm.startswith("**/") and path_obj.match(norm[3:]):
            return True
    return False


def _validate_open_artifact_guard(rel_posix: str, manifest: dict[str, Any]) -> None:
    policy = manifest.get("external_open_artifacts_policy") or {}
    forbidden_prefixes = [
        str(p).lstrip("./").rstrip("/") + "/"
        for p in (manifest.get("forbidden_prefixes") or [])
        if str(p).strip()
    ]
    for prefix in forbidden_prefixes:
        if rel_posix.startswith(prefix):
            raise ValueError(
                f"Blocked open-framework artifact from commercial bundle: '{rel_posix}' "
                f"(matches forbidden prefix '{prefix}')."
            )

    if policy.get("cc_by_nd_4_0_derivatives_allowed") is False and (
        "/templates/" in f"/{rel_posix}" or "/spec/" in f"/{rel_posix}"
    ):
        raise ValueError(
            f"Blocked CC BY-ND 4.0 specification/template path from commercial bundle: '{rel_posix}'."
        )


def resolve_selection(
    manifest: dict[str, Any],
    bundle_name: str | None,
    raw_packages: list[str] | None,
) -> tuple[str, list[str], list[str]]:
    available_packages: dict[str, Any] = manifest.get("packages") or {}
    bundles: dict[str, Any] = manifest.get("bundles") or {}
    feature_map: dict[str, Any] = manifest.get("feature_map") or {}

    selected_packages: list[str] = []
    include_docs: list[str] = []
    label_parts: list[str] = []

    if bundle_name:
        if bundle_name not in bundles:
            raise ValueError(f"Unknown bundle '{bundle_name}'. Available: {', '.join(bundles)}")
        bundle_cfg = bundles[bundle_name]
        selected_packages.extend(bundle_cfg.get("include_packages") or [])
        include_docs.extend(bundle_cfg.get("include_docs") or [])
        label_parts.append(bundle_name)

    if raw_packages:
        for item in raw_packages:
            for pkg in [p.strip() for p in item.split(",") if p.strip()]:
                if pkg not in available_packages:
                    raise ValueError(
                        f"Unknown package '{pkg}'. Available: {', '.join(available_packages)}"
                    )
                if pkg not in selected_packages:
                    selected_packages.append(pkg)
                label_parts.append(pkg)

    if not selected_packages:
        raise ValueError("Provide --bundle or --packages to assemble a bundle.")

    missing_features = [pkg for pkg in selected_packages if pkg not in feature_map]
    if missing_features:
        raise ValueError(
            "Selected packages missing from manifest feature_map: "
            + ", ".join(missing_features)
        )

    raw_slug = bundle_name if bundle_name else "-".join(label_parts)
    bundle_slug = _sanitize_slug(raw_slug)
    return bundle_slug, selected_packages, include_docs


def _resolve_inside_repo(repo_root: Path, rel_path: str) -> tuple[Path, str]:
    root_resolved = repo_root.resolve()
    candidate = (root_resolved / rel_path).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise ValueError(f"Path escapes repository root: '{rel_path}'")
    rel_posix = candidate.relative_to(root_resolved).as_posix()
    return candidate, rel_posix


def collect_files(
    repo_root: Path,
    manifest: dict[str, Any],
    selected_packages: list[str],
    include_docs: list[str],
    include_tests: bool,
) -> list[Path]:
    root_resolved = repo_root.resolve()
    rel_paths: list[str] = []

    shared_core = manifest.get("shared_core") or {}
    rel_paths.extend(shared_core.get("modules") or [])

    packages_cfg = manifest.get("packages") or {}
    for pkg_id in selected_packages:
        pkg_cfg = packages_cfg[pkg_id]
        rel_paths.extend(pkg_cfg.get("modules") or [])
        if include_tests:
            for test_entry in pkg_cfg.get("test_suites") or []:
                target, target_posix = _resolve_inside_repo(repo_root, test_entry)
                _validate_open_artifact_guard(target_posix, manifest)
                if target.is_dir():
                    for file_path in sorted(target.rglob("*")):
                        if file_path.is_file():
                            child_posix = file_path.resolve().relative_to(root_resolved).as_posix()
                            _validate_open_artifact_guard(child_posix, manifest)
                            rel_paths.append(child_posix)
                else:
                    rel_paths.append(target_posix)

    for doc_entry in include_docs:
        _, doc_posix = _resolve_inside_repo(repo_root, doc_entry)
        _validate_open_artifact_guard(doc_posix, manifest)
        rel_paths.append(doc_posix)

    license_file = manifest.get("license_file")
    if isinstance(license_file, str) and license_file.strip():
        _, lic_posix = _resolve_inside_repo(repo_root, license_file.strip())
        _validate_open_artifact_guard(lic_posix, manifest)
        rel_paths.append(lic_posix)

    exclude_globs = [str(g) for g in (manifest.get("exclude_globs") or [])]
    unique_rel_paths = list(dict.fromkeys(rel_paths))

    resolved_files: list[Path] = []
    missing: list[str] = []

    for rel in unique_rel_paths:
        src, rel_posix = _resolve_inside_repo(repo_root, rel)
        _validate_open_artifact_guard(rel_posix, manifest)
        if _matches_any_glob(rel_posix, exclude_globs):
            continue
        if not src.exists():
            missing.append(rel_posix)
        elif src.is_file():
            resolved_files.append(src)

    if missing:
        raise FileNotFoundError(
            "Missing files declared in manifest:\n - " + "\n - ".join(missing)
        )

    return resolved_files


def build_bundle(
    repo_root: Path,
    manifest: dict[str, Any],
    bundle_slug: str,
    selected_packages: list[str],
    files: list[Path],
    output_dir: Path,
    archive_format: str | None,
    dry_run: bool,
) -> Path:
    root_resolved = repo_root.resolve()
    target_dir = output_dir / bundle_slug

    if dry_run:
        print(f"[DRY-RUN] Bundle: {bundle_slug}")
        print(f"[DRY-RUN] Packages (with core): core + {', '.join(selected_packages)}")
        print(f"[DRY-RUN] Target directory: {target_dir}")
        for src in files:
            print(f"  + {src.resolve().relative_to(root_resolved).as_posix()}")
        return target_dir

    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, str]] = []
    for src in files:
        rel = src.resolve().relative_to(root_resolved)
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        manifest_entries.append(
            {
                "path": rel.as_posix(),
                "sha256": _sha256_file(dst),
            }
        )

    feature_map = manifest.get("feature_map") or {}
    included_pkgs = ["core", *selected_packages]
    metadata = {
        "schema_version": manifest.get("schema_version", "1.0"),
        "product": manifest.get("product", "btdr-pro"),
        "version": manifest.get("version", "0.1.0-alpha"),
        "license_model": manifest.get("license_model", "commercial"),
        "bundle": bundle_slug,
        "included_packages": included_pkgs,
        "features": [feature_map.get(pkg, f"btdr.pro.{pkg}") for pkg in included_pkgs],
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": manifest_entries,
    }
    (target_dir / "bundle-manifest.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if archive_format:
        archive_base = output_dir / bundle_slug
        ext = ".zip" if archive_format == "zip" else ".tar.gz"
        existing_archive = Path(f"{archive_base}{ext}")
        if existing_archive.exists():
            existing_archive.unlink()
        archive_path = shutil.make_archive(
            base_name=str(archive_base),
            format=archive_format,
            root_dir=output_dir,
            base_dir=bundle_slug,
        )
        return Path(archive_path)

    return target_dir


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Assemble BtDR-PRO packages based on build-manifest.json."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("packaging/build-manifest.json"),
        help="Path to build-manifest.json",
    )
    parser.add_argument("--bundle", type=str, default=None, help="Predefined bundle name")
    parser.add_argument(
        "--packages",
        type=str,
        action="append",
        default=None,
        help="Comma-separated package list or repeated flag",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("dist/bundles"))
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--archive", choices=["zip", "gztar"], default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent
    manifest_path = args.manifest if args.manifest.is_absolute() else repo_root / args.manifest
    output_dir = args.output_dir if args.output_dir.is_absolute() else repo_root / args.output_dir

    try:
        manifest = load_manifest(manifest_path)
        bundle_slug, selected_packages, include_docs = resolve_selection(
            manifest=manifest,
            bundle_name=args.bundle,
            raw_packages=args.packages,
        )
        files = collect_files(
            repo_root=repo_root,
            manifest=manifest,
            selected_packages=selected_packages,
            include_docs=include_docs,
            include_tests=args.include_tests,
        )
        result = build_bundle(
            repo_root=repo_root,
            manifest=manifest,
            bundle_slug=bundle_slug,
            selected_packages=selected_packages,
            files=files,
            output_dir=output_dir,
            archive_format=args.archive,
            dry_run=args.dry_run,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not args.dry_run:
        print(f"Assembled bundle '{bundle_slug}': {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
