#!/usr/bin/env python3
"""Składa pakiety dystrybucyjne BtDR-PRO na podstawie packaging/build-manifest.json."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_manifest(manifest_path: Path) -> dict:
    # Źródło prawdy w manifeście: wczytuje i waliduje istnienie build-manifest.json
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Nie znaleziono manifestu: {manifest_path}")
    with manifest_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_selection(
    manifest: dict,
    bundle_name: str | None,
    raw_packages: list[str] | None,
) -> tuple[str, list[str], list[str]]:
    # Obsługa dowolnej kombinacji i kolejności: łączy predefiniowany --bundle oraz --packages
    available_packages = manifest.get("packages", {})
    bundles = manifest.get("bundles", {})

    selected_packages: list[str] = []
    include_docs: list[str] = []
    label_parts: list[str] = []

    if bundle_name:
        if bundle_name not in bundles:
            raise ValueError(
                f"Nieznany zestaw '{bundle_name}'. Dostępne: {', '.join(bundles)}"
            )
        bundle_cfg = bundles[bundle_name]
        selected_packages.extend(bundle_cfg.get("include_packages", []))
        include_docs.extend(bundle_cfg.get("include_docs", []))
        label_parts.append(bundle_name)

    if raw_packages:
        for item in raw_packages:
            # Rozbijamy wpisy po przecinku, aby wspierać zarówno --packages a,b jak i wielokrotne użycie flagi
            for pkg in [p.strip() for p in item.split(",") if p.strip()]:
                if pkg not in available_packages:
                    raise ValueError(
                        f"Nieznany pakiet '{pkg}'. Dostępne: {', '.join(available_packages)}"
                    )
                if pkg not in selected_packages:
                    selected_packages.append(pkg)
                label_parts.append(pkg)

    if not selected_packages:
        raise ValueError("Podaj --bundle lub --packages, aby złożyć paczkę.")

    # Dla predefiniowanego zestawu używamy jego nazwy, a dla własnej listy pakietów budujemy czytelny slug
    bundle_slug = "-".join(label_parts) if not bundle_name else bundle_name
    return bundle_slug, selected_packages, include_docs


def collect_files(
    repo_root: Path,
    manifest: dict,
    selected_packages: list[str],
    include_docs: list[str],
    include_tests: bool,
) -> list[Path]:
    # Zbiera moduły z shared_core i wybranych pakietów, opcjonalnie dodając testy oraz dokumentację
    rel_paths: list[str] = []

    # shared_core jest zawsze dołączany, ponieważ każdy pakiet funkcjonalny opiera się na rdzeniu
    shared_core = manifest.get("shared_core", {})
    rel_paths.extend(shared_core.get("modules", []))

    packages_cfg = manifest.get("packages", {})
    for pkg_id in selected_packages:
        pkg_cfg = packages_cfg[pkg_id]
        rel_paths.extend(pkg_cfg.get("modules", []))
        if include_tests:
            # Katalogi testowe rozwijamy rekurencyjnie do pojedynczych plików, aby zachować pełną strukturę fixtur
            for test_entry in pkg_cfg.get("test_suites", []):
                target = repo_root / test_entry
                if target.is_dir():
                    for file_path in sorted(target.rglob("*")):
                        if file_path.is_file():
                            rel_paths.append(file_path.relative_to(repo_root).as_posix())
                else:
                    rel_paths.append(test_entry)

    rel_paths.extend(include_docs)

    # Deduplikacja z zachowaniem kolejności, aby uniknąć wielokrotnego kopiowania tych samych plików
    unique_rel_paths = list(dict.fromkeys(rel_paths))

    resolved_files: list[Path] = []
    missing: list[str] = []
    for rel in unique_rel_paths:
        src = repo_root / rel
        if not src.exists():
            missing.append(rel)
        elif src.is_file():
            resolved_files.append(src)

    # Przerywamy budowę, jeśli manifest wskazuje na plik, którego nie ma w repozytorium
    if missing:
        raise FileNotFoundError(
            "Brakuje plików zadeklarowanych w manifeście:\n - " + "\n - ".join(missing)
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
    # Izolacja paczki: każdy zestaw trafia do własnego katalogu w output_dir
    target_dir = output_dir / bundle_slug

    # Tryb --dry-run: podgląd składu paczki bez modyfikacji systemu plików
    if dry_run:
        print(f"[DRY-RUN] Zestaw: {bundle_slug}")
        print(f"[DRY-RUN] Pakiety (z core): core + {', '.join(selected_packages)}")
        print(f"[DRY-RUN] Katalog docelowy: {target_dir}")
        for src in files:
            print(f"  + {src.relative_to(repo_root).as_posix()}")
        return target_dir

    # Czyścimy poprzednią wersję paczki, aby nie zostały w niej stare pliki z wcześniejszych buildów
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    for src in files:
        rel = src.relative_to(repo_root)
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Zapisujemy metadane składu paczki, aby łatwo zweryfikować jej zawartość i pakiety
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

    # Opcjonalne pakowanie do archiwum (.zip lub .tar.gz) po przygotowaniu katalogu paczki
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
    # Konfiguracja interfejsu CLI dla składania zestawów, pakietów, testów, archiwów i trybu dry-run
    parser = argparse.ArgumentParser(
        description="Składa pakiety BtDR-PRO na podstawie build-manifest.json."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("packaging/build-manifest.json"),
        help="Ścieżka do pliku build-manifest.json",
    )
    parser.add_argument(
        "--bundle",
        type=str,
        default=None,
        help="Nazwa predefiniowanego zestawu z sekcji 'bundles' (np. full-pro)",
    )
    parser.add_argument(
        "--packages",
        type=str,
        action="append",
        default=None,
        help="Lista pakietów oddzielona przecinkami lub podana wielokrotnie (np. lifecycle,traceability)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist/bundles"),
        help="Katalog wyjściowy dla złożonych paczek",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="Dołącza testy i fixtury przypisane do wybranych pakietów",
    )
    parser.add_argument(
        "--archive",
        choices=["zip", "gztar"],
        default=None,
        help="Opcjonalnie pakuje wynikowy katalog do archiwum (zip lub gztar)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Pokazuje listę plików bez kopiowania i zapisu",
    )
    return parser.parse_args()


def main() -> int:
    # Punkt wejścia: rozwiązuje ścieżki względem katalogu głównego repozytorium i koordynuje budowę paczki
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
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    if not args.dry_run:
        print(f"Złożono paczkę '{bundle_slug}': {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
