#!/usr/bin/env python3
"""Validates BtDR-PRO licenses and enforces package-level feature entitlements."""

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

# Maps package identifiers to the canonical feature names declared in build-manifest.json.
PACKAGE_FEATURE_MAP: dict[str, str] = {
    "core": "btdr.pro.core",
    "traceability": "btdr.pro.traceability",
    "governance": "btdr.pro.governance",
    "lifecycle": "btdr.pro.lifecycle",
    "reporting": "btdr.pro.reporting",
}


class LicenseError(PermissionError):
    """Raised when a license is missing, malformed, expired, or lacks a requested package."""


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
    # Support two inputs:
    # 1) signed token '<base64_json>.<hex_hmac>',
    # 2) raw JSON object (useful for local development and automated tests).
    trimmed = raw_value.strip()
    if not trimmed:
        raise LicenseError("License key is empty.")

    if "." in trimmed and not trimmed.startswith("{"):
        payload_b64, signature_hex = trimmed.split(".", 1)
        # Restore Base64 padding so URL-safe tokens decode cleanly even if '=' was trimmed.
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        try:
            decoded_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
            payload = json.loads(decoded_bytes.decode("utf-8"))
        except Exception as exc:
            raise LicenseError("Malformed encoded license token.") from exc
        return payload, signature_hex

    try:
        payload = json.loads(trimmed)
    except json.JSONDecodeError as exc:
        raise LicenseError("License key is neither valid JSON nor a signed token.") from exc

    sig = payload.get("signature") if isinstance(payload, dict) else None
    return payload, sig if isinstance(sig, str) else None


def _verify_signature(payload: dict[str, Any], signature_hex: str | None, secret: str | None) -> bool:
    # When a signing secret is configured, enforce a valid HMAC-SHA256 signature.
    # Without a secret, only structural and expiration checks are performed (dev/offline mode).
    if not secret:
        return False
    if not signature_hex:
        raise LicenseError("Signature verification is enabled, but the license is unsigned.")

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected_digest = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_digest, signature_hex.lower()):
        raise LicenseError("License digital signature is invalid.")
    return True


def _extract_packages(payload: dict[str, Any]) -> frozenset[str]:
    # Licenses may list packages directly ('packages': ['lifecycle'])
    # or declare manifest feature strings ('features': ['btdr.pro.lifecycle']).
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
        raise LicenseError("Invalid 'expires_at' timestamp format.")
    try:
        dt = datetime.fromisoformat(raw_exp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LicenseError(f"Unable to parse expiration timestamp: {raw_exp}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_license(
    license_key: str | None = None,
    license_file: Path | None = None,
    signing_secret: str | None = None,
) -> LicenseInfo:
    # License resolution order: explicit key/argument -> explicit/env file -> env license key.
    raw_source = license_key
    resolved_file = license_file or (
        Path(os.environ["BTDR_PRO_LICENSE_FILE"]) if os.environ.get("BTDR_PRO_LICENSE_FILE") else None
    )

    if not raw_source and resolved_file:
        if not resolved_file.is_file():
            raise LicenseError(f"License file not found: {resolved_file}")
        raw_source = resolved_file.read_text(encoding="utf-8")

    if not raw_source:
        raw_source = os.environ.get("BTDR_PRO_LICENSE_KEY")

    if not raw_source:
        raise LicenseError(
            "BtDR-PRO license not found. Set BTDR_PRO_LICENSE_KEY, BTDR_PRO_LICENSE_FILE, or pass --license-file."
        )

    payload, signature_hex = _decode_raw_license(raw_source)
    if not isinstance(payload, dict):
        raise LicenseError("License payload must be a JSON object.")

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

    # Check expiration immediately on load so expired licenses are rejected early.
    if info.is_expired():
        raise LicenseError(
            f"License '{info.license_id}' expired on {info.expires_at_utc.isoformat()}."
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
    # Shared entitlement gate invoked by feature packages before running PRO operations.
    normalized = package_id.strip().lower()
    info = license_info or load_license()
    if info.is_expired():
        raise LicenseError(f"License '{info.license_id}' has expired.")
    if normalized != "core" and normalized not in info.allowed_packages:
        feature_name = PACKAGE_FEATURE_MAP.get(normalized, f"btdr.pro.{normalized}")
        raise LicenseError(
            f"Package '{normalized}' is not licensed (requires feature: {feature_name})."
        )
    return info


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate a BtDR-PRO license and verify package entitlements."
    )
    parser.add_argument(
        "--license-file",
        type=Path,
        default=None,
        help="Path to the license file",
    )
    parser.add_argument(
        "--check-package",
        type=str,
        default=None,
        help="Optional package name to verify (e.g., traceability, governance, lifecycle, reporting)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output verification result as JSON",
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
            print(f"License valid: {info.license_id} ({info.customer})")
            print(f"Active packages: {', '.join(sorted(info.allowed_packages))}")
            if args.check_package:
                print(f"Package access '{args.check_package}': OK")
    except LicenseError as exc:
        if args.json:
            sys.stdout.write(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False) + "\n")
        else:
            print(f"License error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
