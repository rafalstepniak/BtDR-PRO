#!/usr/bin/env python3
"""Assembles BtDR-PRO distribution bundles based on packaging/build-manifest.json."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_manifest(manifest_path: Path) -> dict:
    # Single source of truth in the manifest: loads and validates build-manifest.json
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    with manifest_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_selection(
    manifest: dict,
    bundle_name: str | None,
    raw_packages: list[str] | None,
) -> tuple[str, list[str], list[str]]:
    # Supports arbitrary combinations and ordering: merges a predefined --bundle and/or --packages
    available_packages = manifest.get("packages", {})
    bundles = manifest.get("bundles", {})

    selected_packages: list[str] = []
    include_docs: list[str] = []
    label_parts: list[str] = []

    if bundle_name:
        if bundle_name not in bundles:
            raise ValueError(
                f"Unknown bundle '{bundle_name}'. Available: {', '.join(bundles)}"
            )
        bundle_cfg = bundles[bundle_name]
        selected_packages.extend(bundle_cfg.get("include_packages", []))
        include_docs.extend(bundle_cfg.get("include_docs", []))
        label_parts.append(bundle_name)

    if raw_packages:
        for item in raw_packages:
            # Split comma-separated entries to support both --packages a,b and repeated flags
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

    # Use the predefined bundle name when specified; otherwise build a readable slug from packages
    bundle_slug = "-".join(label_parts) if not bundle_name else bundle_name
    return bundle_slug, selected_packages, include_docs


def collect_files(
    repo_root: Path,
    manifest: dict,
    selected_packages: list[str],
    include_docs: list[str],
    include_tests: bool,
) -> list[Path]:
    # Collects modules from shared_core and selected packages, optionally including tests and docs
    rel_paths: list[str] = []

    # shared_core is always included because every feature package depends on the core layer
    shared_core = manifest.get("shared_core", {})
    rel_paths.extend(shared_core.get("modules", []))

    packages_cfg = manifest.get("packages", {})
    for pkg_id in selected_packages:
        pkg_cfg = packages_cfg[pkg_id]
        rel_paths.extend(pkg_cfg.get("modules", []))
        if include_tests:
            # Expand test directories recursively into individual files to preserve fixture trees
            for test_entry in pkg_cfg.get("test_suites", []):
                target = repo_root / test_entry
                if target.is_dir():
                    for file_path in sorted(target.rglob("*")):
                        if file_path.is_file():
                            rel_paths.append(file_path.relative_to(repo_root).as_posix())
                else:
                    rel_paths.append(test_entry)

    rel_paths.extend(include_docs)

    # Deduplicate while preserving order so files are not copied multiple times
    unique_rel_paths = list(dict.fromkeys(rel_paths))

    resolved_files: list[Path] = []
    missing: list[str] = []
    for rel in unique_rel_paths:
        src = repo_root / rel
        if not src.exists():
            missing.append(rel)
        elif src.is_file():
            resolved_files.append(src)

    # Fail fast if the manifest references files missing from the repository
    if missing:
        raise FileNotFoundError(
            "Missing files declared in manifest:\n - " + "\n - ".join(missing)
        )

    return resolved_files


def build_bundle(
    repo_root: Path,
    manifest: dict,
    bundle_slug: str,
    selected_packages: list[str],
    files: list[Path],
    output_dir: Path,
    archive_format: str | None,
    dry_run: bool,
) -> Path:
    # Bundle isolation: each selection goes into its own subdirectory under output_dir
    target_dir = output_dir / bundle_slug

    # --dry-run mode: preview bundle contents without touching the filesystem
    if dry_run:
        print(f"[DRY-RUN] Bundle: {bundle_slug}")
        print(f"[DRY-RUN] Packages (with core): core + {', '.join(selected_packages)}")
        print(f"[DRY-RUN] Target directory: {target_dir}")
        for src in files:
            print(f"  + {src.relative_to(repo_root).as_posix()}")
        return target_dir

    # Clean any prior build output for this bundle so stale files do not linger
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    for src in files:
        rel = src.relative_to(repo_root)
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Emit bundle-manifest.json inside the assembled bundle for traceability and verification
    metadata = {
        "product": manifest.get("product", "btdr-pro"),
        "version": manifest.get("version", "1.0.0-pro"),
        "bundle": bundle_slug,
        "included_packages": ["core", *selected_packages],
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": [src.relative_to(repo_root).as_posix() for src in files],
    }
    (target_dir / "bundle-manifest.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # Optionally archive the assembled bundle directory (.zip or .tar.gz)
    if archive_format:
        archive_base = output_dir / bundle_slug
        archive_path = shutil.make_archive(
            base_name=str(archive_base),
            format=archive_format,
            root_dir=output_dir,
            base_dir=bundle_slug,
        )
        return Path(archive_path)

    return target_dir


def parse_args() -> argparse.Namespace:
    # CLI configuration for assembling bundles, custom package lists, tests, archives, and dry runs
    parser = argparse.ArgumentParser(
        description="Assemble BtDR-PRO packages based on build-manifest.json."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("packaging/build-manifest.json"),
        help="Path to build-manifest.json",
    )
    parser.add_argument(
        "--bundle",
        type=str,
        default=None,
        help="Name of a predefined bundle from 'bundles' (e.g., full-pro)",
    )
    parser.add_argument(
        "--packages",
        type=str,
        action="append",
        default=None,
        help="Comma-separated package list or repeated flag (e.g., lifecycle,traceability)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist/bundles"),
        help="Output directory for assembled bundles",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="Include test suites and fixtures for the selected packages",
    )
    parser.add_argument(
        "--archive",
        choices=["zip", "gztar"],
        default=None,
        help="Optionally package the output directory into an archive (zip or gztar)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned files without copying or writing output",
    )
    return parser.parse_args()


def main() -> int:
    # Entry point: resolves paths relative to the repository root and orchestrates bundle assembly
    args = parse_args()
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
