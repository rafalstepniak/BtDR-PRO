from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from btdr_pro.core.graph import build_graph_from_records
from btdr_pro.core.licensing import LicenseError, load_license, require_package
from btdr_pro.core.loader import audit_supersession_consistency, load_btdr_records


def _sign_token(payload: dict, secret: str) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    b64 = base64.urlsafe_b64encode(canonical).decode("ascii").rstrip("=")
    return f"{b64}.{sig}"


def test_signed_license_validates_and_checks_package() -> None:
    secret = "test-secret"
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    payload = {
        "license_id": "LIC-001",
        "customer": "Acme",
        "expires_at": (now + timedelta(days=30)).isoformat(),
        "features": ["btdr.pro.traceability"],
    }
    token = _sign_token(payload, secret)
    info = load_license(license_key=token, signing_secret=secret, require_signature=True, now=now)
    assert info.signature_verified is True
    assert require_package("traceability", info, now=now).license_id == "LIC-001"
    with pytest.raises(LicenseError):
        require_package("governance", info, now=now)


def test_unsigned_license_rejected_without_dev_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BTDR_PRO_LICENSE_SECRET", raising=False)
    monkeypatch.delenv("BTDR_PRO_ALLOW_UNSIGNED", raising=False)
    raw = json.dumps({"license_id": "DEV-1", "packages": ["traceability"]})
    with pytest.raises(LicenseError):
        load_license(license_key=raw, require_signature=True)


def test_expired_license_rejected_even_for_core() -> None:
    secret = "test-secret"
    past = datetime(2025, 1, 1, tzinfo=timezone.utc)
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    payload = {
        "license_id": "LIC-OLD",
        "customer": "Acme",
        "expires_at": past.isoformat(),
        "packages": ["traceability"],
    }
    token = _sign_token(payload, secret)
    with pytest.raises(LicenseError):
        load_license(license_key=token, signing_secret=secret, require_signature=True, now=now)


def test_loader_superseded_without_backlink_is_non_blocking_warning(tmp_path: Path) -> None:
    (tmp_path / "ADR-0001.md").write_text(
        "---\nid: ADR-0001\ntype: adr\nstatus: Superseded\ndate: 2026-01-10\nowners: [arch]\n---\nOld.\n",
        encoding="utf-8",
    )
    (tmp_path / "ADR-0002.md").write_text(
        "---\nid: ADR-0002\ntype: adr\nstatus: Accepted\ndate: 2026-02-01\nowners: [arch]\nsupersedes: ADR-0001\n---\nNew.\n",
        encoding="utf-8",
    )
    records = load_btdr_records(tmp_path)
    assert len(records) == 2
    old = next(r for r in records if r.id == "ADR-0001")
    assert any("superseded_by" in w for w in old.warnings)

    findings = audit_supersession_consistency(records)
    kinds = {f["kind"] for f in findings}
    assert "missing_backlink_superseded_by" in kinds
    assert "superseded_without_successor_ref" in kinds


def test_graph_clone_prevents_base_mutation(tmp_path: Path) -> None:
    (tmp_path / "BDR-0001.md").write_text(
        "---\nid: BDR-0001\ntype: bdr\nstatus: Accepted\ndate: 2026-01-01\nowners: [biz]\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "ADR-0001.md").write_text(
        "---\nid: ADR-0001\ntype: adr\nstatus: Accepted\ndate: 2026-01-02\nowners: [arch]\nimplements_bdr: [BDR-0001]\n---\n",
        encoding="utf-8",
    )
    base = build_graph_from_records(load_btdr_records(tmp_path))
    clone = base.clone()
    clone.filter_nodes(record_types={"BDR"})
    assert len(clone.nodes) == 1
    assert len(base.nodes) == 2
