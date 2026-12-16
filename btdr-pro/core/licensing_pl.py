#!/usr/bin/env python3
"""Weryfikuje licencję BtDR-PRO i uprawnienia do aktywnych pakietów funkcjonalnych."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Mapowanie identyfikatorów pakietów na standardowe nazwy cech licencyjnych z manifestu.
PACKAGE_FEATURE_MAP: dict[str, str] = {
    "core": "btdr.pro.core",
    "traceability": "btdr.pro.traceability",
    "governance": "btdr.pro.governance",
    "lifecycle": "btdr.pro.lifecycle",
    "reporting": "btdr.pro.reporting",
}


class LicenseError(PermissionError):
    """Zgłaszany, gdy licencja jest nieobecna, niepoprawna, wygasła lub nie obejmuje pakietu."""


@dataclass(frozen=True)
class LicenseInfo:
    license_id: str
    customer: str
    expires_at_utc: datetime | None
    allowed_packages: frozenset[str]
    signature_verified: bool
    raw_payload: dict[str, Any]

    def is_expired(self, now: datetime | None = None) -> bool:
        if self.expires_at_utc is None:
            return False
        current = now or datetime.now(timezone.utc)
        return current >= self.expires_at_utc


def _decode_raw_license(raw_value: str) -> tuple[dict[str, Any], str | None]:
    # Obsługujemy dwa formaty wejściowe:
    # 1) token typu '<base64_json>.<hex_hmac>' z podpisem,
    # 2) bezpośredni dokument JSON (np. w środowiskach lokalnych lub testach).
    trimmed = raw_value.strip()
    if not trimmed:
        raise LicenseError("Pusty klucz licencyjny.")

    if "." in trimmed and not trimmed.startswith("{"):
        payload_b64, signature_hex = trimmed.split(".", 1)
        # Uzupełniamy padding Base64, aby dekodowanie działało niezależnie od obcięcia '='.
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        try:
            decoded_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
            payload = json.loads(decoded_bytes.decode("utf-8"))
        except Exception as exc:
            raise LicenseError("Niepoprawny format zakodowanego klucza licencyjnego.") from exc
        return payload, signature_hex

    try:
        payload = json.loads(trimmed)
    except json.JSONDecodeError as exc:
        raise LicenseError("Klucz licencyjny nie jest poprawnym JSON-em ani tokenem.") from exc

    sig = payload.get("signature") if isinstance(payload, dict) else None
    return payload, sig if isinstance(sig, str) else None


def _verify_signature(payload: dict[str, Any], signature_hex: str | None, secret: str | None) -> bool:
    # Jeśli podano sekret weryfikacji, wymagamy poprawnego podpisu HMAC-SHA256.
    # Bez sekretu weryfikujemy tylko strukturę i ważność licencji (tryb offline/dev).
    if not secret:
        return False
    if not signature_hex:
        raise LicenseError("Wymagana weryfikacja podpisu, ale licencja nie zawiera podpisu.")

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected_digest = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_digest, signature_hex.lower()):
        raise LicenseError("Podpis cyfrowy licencji jest nieprawidłowy.")
    return True


def _extract_packages(payload: dict[str, Any]) -> frozenset[str]:
    # Licencja może podawać pakiety bezpośrednio ('packages': ['lifecycle'])
    # lub przez nazwy cech ('features': ['btdr.pro.lifecycle']).
    packages: set[str] = {"core"}

    raw_pkgs = payload.get("packages")
    if isinstance(raw_pkgs, list):
        for item in raw_pkgs:
            if isinstance(item, str) and item.strip():
                packages.add(item.strip().lower())

    raw_features = payload.get("features")
    if isinstance(raw_features, list):
        reverse_map = {feat.lower(): pkg for pkg, feat in PACKAGE_FEATURE_MAP.items()}
        for feat in raw_features:
            if isinstance(feat, str):
                pkg = reverse_map.get(feat.strip().lower())
                if pkg:
                    packages.add(pkg)

    return frozenset(packages)


def _parse_expiration(raw_exp: Any) -> datetime | None:
    if raw_exp is None:
        return None
    if not isinstance(raw_exp, str) or not raw_exp.strip():
        raise LicenseError("Niepoprawny format daty wygaśnięcia 'expires_at'.")
    try:
        dt = datetime.fromisoformat(raw_exp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LicenseError(f"Nie można sparsować daty wygaśnięcia: {raw_exp}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_license(
    license_key: str | None = None,
    license_file: Path | None = None,
    signing_secret: str | None = None,
) -> LicenseInfo:
    # Priorytet źródła licencji: jawny argument -> plik -> zmienne środowiskowe.
    raw_source = license_key
    resolved_file = license_file or (
        Path(os.environ["BTDR_PRO_LICENSE_FILE"]) if os.environ.get("BTDR_PRO_LICENSE_FILE") else None
    )

    if not raw_source and resolved_file:
        if not resolved_file.is_file():
            raise LicenseError(f"Plik licencji nie istnieje: {resolved_file}")
        raw_source = resolved_file.read_text(encoding="utf-8")

    if not raw_source:
        raw_source = os.environ.get("BTDR_PRO_LICENSE_KEY")

    if not raw_source:
        raise LicenseError(
            "Brak licencji BtDR-PRO. Ustaw BTDR_PRO_LICENSE_KEY, BTDR_PRO_LICENSE_FILE lub podaj --license-file."
        )

    payload, signature_hex = _decode_raw_license(raw_source)
    if not isinstance(payload, dict):
        raise LicenseError("Ładunek licencji musi być obiektem JSON.")

    secret = signing_secret if signing_secret is not None else os.environ.get("BTDR_PRO_LICENSE_SECRET")
    verified = _verify_signature(payload=payload, signature_hex=signature_hex, secret=secret)

    expires_at = _parse_expiration(payload.get("expires_at"))
    info = LicenseInfo(
        license_id=str(payload.get("license_id") or "unknown"),
        customer=str(payload.get("customer") or "unknown"),
        expires_at_utc=expires_at,
        allowed_packages=_extract_packages(payload),
        signature_verified=verified,
        raw_payload=payload,
    )

    # Sprawdzamy ważność czasową od razu przy wczytaniu, aby nie dopuścić wygasłej licencji.
    if info.is_expired():
        raise LicenseError(
            f"Licencja '{info.license_id}' wygasła w dniu {info.expires_at_utc.isoformat()}."
        )

    return info


def has_package(package_id: str, license_info: LicenseInfo | None = None) -> bool:
    normalized = package_id.strip().lower()
    if normalized == "core":
        return True
    info = license_info or load_license()
    if info.is_expired():
        return False
    return normalized in info.allowed_packages


def require_package(package_id: str, license_info: LicenseInfo | None = None) -> LicenseInfo:
    # Centralna bramka uprawnień wywoływana przez moduły pakietowe przed wykonaniem operacji PRO.
    normalized = package_id.strip().lower()
    info = license_info or load_license()
    if info.is_expired():
        raise LicenseError(f"Licencja '{info.license_id}' wygasła.")
    if normalized != "core" and normalized not in info.allowed_packages:
        feature_name = PACKAGE_FEATURE_MAP.get(normalized, f"btdr.pro.{normalized}")
        raise LicenseError(
            f"Brak uprawnienia do pakietu '{normalized}' (wymagana cecha: {feature_name})."
        )
    return info


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Weryfikuje licencję BtDR-PRO i sprawdza dostęp do wskazanych pakietów."
    )
    parser.add_argument(
        "--license-file",
        type=Path,
        default=None,
        help="Ścieżka do pliku licencji",
    )
    parser.add_argument(
        "--check-package",
        type=str,
        default=None,
        help="Opcjonalny pakiet do zweryfikowania (np. traceability, governance, lifecycle, reporting)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Wypisuje wynik weryfikacji w formacie JSON",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        info = load_license(license_file=args.license_file)
        if args.check_package:
            require_package(args.check_package, info)

        result = {
            "valid": True,
            "license_id": info.license_id,
            "customer": info.customer,
            "expires_at_utc": info.expires_at_utc.isoformat() if info.expires_at_utc else None,
            "allowed_packages": sorted(info.allowed_packages),
            "signature_verified": info.signature_verified,
            "checked_package": args.check_package,
        }
        if args.json:
            sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        else:
            print(f"Licencja poprawna: {info.license_id} ({info.customer})")
            print(f"Aktywne pakiety: {', '.join(sorted(info.allowed_packages))}")
            if args.check_package:
                print(f"Dostęp do pakietu '{args.check_package}': OK")
    except LicenseError as exc:
        if args.json:
            sys.stdout.write(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False) + "\n")
        else:
            print(f"Błąd licencji: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
