# BtDR-PRO Governance (`btdr_pro.governance`)

Samodzielny, lekki moduł oceny polityk dla rekordów decyzyjnych BtDR w Markdownie. Weryfikuje deklaratywne reguły JSON/YAML i zwraca werdykt bramki (`pass`, `warn`, `block`) bez budowania silnika workflow ani modyfikacji plików rekordów.

## Architektura i gwarancje

* **Niezależność modułu:** Zależy wyłącznie od `btdr_pro.core` (`load_btdr_records`, `require_package`). Brak twardej zależności od `lifecycle`, `traceability` ani `reporting`.
* **Tryb tylko do odczytu:** Nie modyfikuje frontmatter ani treści plików `.md`; bezpieczny przy równoległych uruchomieniach w CI.
* **Brak duplikacji `reporting`:** Zwraca minimalny wynik bramki (`policy_id`, `status`, `exit_code`, `findings`), który może służyć w CI lub jako opcjonalny wsad dla modułu `reporting`.
* **Licencjonowanie:** CLI wymusza `require_package("governance", require_signature=not args.allow_unsigned)`.

## Składniki modułu

| Komponent | Rola | Eksport / CLI |
| --- | --- | --- |
| `__init__.py` | Publiczne eksporty pakietu | `GovernancePolicy`, `load_policy`, `EvaluationResult`, `PolicyFinding`, `evaluate_governance_policy` |
| `policy.py` | Wczytuje i waliduje opcjonalny plik polityki JSON/YAML | `GovernancePolicy`, `load_policy(policy_path)` |
| `evaluator.py` | Ocenia `required_fields`, `allowed_statuses` oraz `max_age_days` | `evaluate_governance_policy(...)`, `EvaluationResult`, `PolicyFinding` |
| `cli.py` | Wejście CLI (JSON na `stdout`, kody wyjścia `0` dla `pass`/`warn` lub `1` dla `block`/błędu) | `python -m btdr_pro.governance.cli` |

## Kontrakt polityki (JSON / YAML)

```json
{
  "policy_id": "org-default",
  "severity": "warn",
  "required_fields": {
    "ADR": ["owners", "effective_from"]
  },
  "allowed_statuses": ["Draft", "Proposed", "Accepted", "Superseded", "Deprecated", "Rejected"],
  "max_age_days": 180,
  "exempt_autonomous": true
}
```

* Gdy `--policy` nie jest podane, `load_policy(None)` zwraca domyślną politykę bazową.
* Pliki `.yaml` / `.yml` wymagają `PyYAML`; w przeciwnym razie `load_policy` zgłasza `ValueError`.

## Użycie CLI

```bash
python -m btdr_pro.governance.cli --records-dir ./records --allow-unsigned
python -m btdr_pro.governance.cli --records-dir ./records --policy ./governance-policy.json --as-of 2026-12-29 --allow-unsigned
```

## Użycie API w Pythonie

```python
from datetime import date
from pathlib import Path

from btdr_pro.governance import evaluate_governance_policy, load_policy

policy = load_policy(Path("./governance-policy.json"))
result = evaluate_governance_policy(
    Path("./records"),
    policy=policy,
    as_of=date(2026, 12, 29),
)
print(result.status, result.exit_code, len(result.findings))
```

## Uwagi operacyjne i przypadki brzegowe

* **Kody wyjścia:** Naruszenia `block` dają `exit_code = 1`; same ostrzeżenia `warn` zwracają domyślnie `exit_code = 0`.
* **Obliczanie wieku:** Korzysta z `effective_from` lub `date` przyciętych do `[:10]` i pomija rekordy z brakującą lub niepoprawną datą ISO.
* **Rekordy autonomiczne:** Rekordy z `autonomous: true` są wyłączone z `max_age_days`, gdy `exempt_autonomous` ma wartość `true`.
