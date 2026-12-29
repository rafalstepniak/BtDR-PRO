# Raportowanie BtDR-PRO (`btdr_pro.reporting`)

Wieloprofilowy moduł raportowania (delivery, inżynieryjnego, QA, zarządczego oraz audytowego) dla **BtDR-PRO**. Agreguje opcjonalne, znormalizowane dane wejściowe (JSON / `dict`) z `governance`, `lifecycle` oraz `traceability` do jednego obiektu `ReportSummary` (JSON + Markdown) — bez modyfikacji plików źródłowych i bez sprzężenia importowego z sąsiednimi modułami.

## Cel biznesowy i granice MVP

* **Odbiorcy:** Delivery Leadzi / PM-owie / PO, architekci i Tech Leadzi, Test Managerowie / QA Leadzi, zarząd i dyrektorzy oraz audyt / GRC / security (tryb opcjonalny przez profil `audit` lub flagę `--include-audit`).
* **Wartość:** Jeden powtarzalny obraz zgodności z politykami (`block` / `warn` / `pass`), sygnałów cyklu życia (`stale_records`), luk pokrycia śledzalności (`gaps`), „ślepych plamek” (`sources_missing`) oraz listy działań naprawczych (`next_actions`).
* **Świadomie poza zakresem MVP:** brak ponownej ewaluacji reguł, brak silnika PDF/HTML, brak bezpośrednich importów uruchomieniowych z `btdr_pro.lifecycle` oraz `btdr_pro.traceability`.

## Profile raportów i odbiorcy

Wszystkie profile korzystają ze wspólnego jądra (`ReportInput` -> `build_report()` -> `ReportSummary`) i różnią się kolejnością sekcji, priorytetem sygnałów oraz tym, czy renderowana jest sekcja audytowa:

| Profil (`report_profile`) | Domyślny odbiorca | Priorytet na górze | Sekcja Audit / GRC | Główne pytania |
| :--- | :--- | :--- | :--- | :--- |
| `delivery` (domyślny) | PM, Delivery Lead, PO | Ślepe plamki, luki ciągłości, blokady, Next Actions | Ukryta (chyba że `--include-audit`) | Czy dowozimy to, co wynika z decyzji, i co blokuje start/release? |
| `engineering` | Architekci, Tech Leadzi | Dług decyzyjny, przeterminowanie, luki ciągłości, blokady | Ukryta (chyba że `--include-audit`) | Gdzie baseline rozjechał się z rzeczywistością? |
| `qa` | Test Manager, Test Lead | Pokrycie i weryfikacja TDR, blokady, ślepe plamki | Ukryta (chyba że `--include-audit`) | Co nie ma dowodu weryfikacji lub pokrycia? |
| `executive` | Zarząd, Dyrektorzy | Podsumowanie gotowości i bramki, ślepe plamki, blokady | Ukryta (chyba że `--include-audit`) | Czy możemy bezpiecznie iść dalej i gdzie są ślepe plamki? |
| `audit` | Audyt, GRC, Security | Poświadczenie i ślad audytowy, blokady, luki ciągłości | Zawsze widoczna | Czy mamy dowód rozliczalności dla audytu i regulacji? |

## Architektura i przepływ stanów

```mermaid
stateDiagram-v2
    [*] --> empty: brak źródeł
    empty --> block: dowolne znalezisko ma severity == "block" (exit_code=1)
    empty --> warn: ostrzeżenia (brak źródeł) lub znaleziska warn (exit_code=0)
    empty --> pass: źródła obecne, brak block/warn/missing warnings (exit_code=0)
    pass --> block: dowolne znalezisko ma severity == "block" (exit_code=1)
    warn --> block: dowolne znalezisko ma severity == "block" (exit_code=1)
```

### Struktura modułu

* `__init__.py` — publiczne eksporty: `FindingSeverity`, `ReportFinding`, `ReportFormat`, `ReportInput`, `ReportProfile`, `ReportStatus`, `ReportSummary`, `build_report`.
* `contracts.py` — niezmienne kontrakty wejścia/wyjścia i typy domenowe z jawną walidacją (`TypeError` przy złym kształcie).
* `generator.py` — czysta agregacja dla `governance`, `lifecycle` i `traceability`, liczniki KPI, ostrzeżenia o brakujących źródłach, `next_actions` oraz renderowanie Markdown pod profil.
* `cli.py` — CLI chronione licencją (`require_package("reporting", require_signature=not args.allow_unsigned)`) z obsługą `--profile`, `--include-audit` i `--format`.

## Kontrakty danych

### Wejście: `ReportInput`

* `governance: dict[str, Any] | None = None` — oczekiwane klucze: `status`, `findings` (lista słowników z `record_id`, `rule`, `severity`, `message`, opcjonalnie `owner`).
* `lifecycle: dict[str, Any] | None = None` — opcjonalna lista `stale_records` (słowniki z `record_id`, `age_days`, `owner`).
* `traceability: dict[str, Any] | None = None` — opcjonalna lista `gaps` (słowniki z `record_id` lub `id`, `rule`, `severity`, `message`, `owner`).
* `profile: ReportProfile = "delivery"` — profil raportu (`delivery`, `engineering`, `qa`, `executive`, `audit`).
* `include_audit: bool = False` — dołącza sekcję `Attestation & Audit Trail` także w profilach nieaudytowych.
* `context: dict[str, Any]` — opcjonalne metadane (`initiative`, `release_ref`, `manifest_version`, `bundle_name`).

### Wyjście: `ReportSummary`

* `status`: `"empty" | "pass" | "warn" | "block"`
* `exit_code`: `0` (`empty`, `pass`, `warn`) lub `1` (`block`)
* `profile`: aktywny `ReportProfile`
* `sources_present` / `sources_missing`
* `warnings`: jawne komunikaty o brakujących źródłach (`Missing source: <nazwa>`)
* `counts`: `governance_block`, `governance_warn`, `lifecycle_warn`, `traceability_gaps`
* `findings`: znormalizowana lista obiektów `ReportFinding`
* `next_actions`: działania naprawcze (`record_id`, `owner`, `action`) dla wpisów `block` oraz `warn`
* `markdown`: raport Markdown uporządkowany pod wybrany profil

## Uruchomienie z CLI

```bash
python -m btdr_pro.reporting.cli \
  --governance artifacts/governance.json \
  --lifecycle artifacts/lifecycle.json \
  --traceability artifacts/traceability.json \
  --profile qa \
  --include-audit \
  --format md \
  --allow-unsigned
```

### Kody wyjścia i zabezpieczenia

* `block` (albo błędne wejście / błąd JSON / brak licencji): kod wyjścia `1`.
* `empty` / `pass` / `warn`: kod wyjścia `0` (brak źródła nigdy nie oznacza zerowego ryzyka — zawsze trafia do `sources_missing` i `warnings`).
* Brak licencji przy `require_signature=True` podnosi `LicenseError`.

## KPI i wymagania niefunkcjonalne (NFR)

* **SLA ślepych plamek:** brakujące źródła nie mogą być ukrywane jako zerowe ryzyko; zawsze pojawiają się w `sources_missing`, `warnings` oraz sekcji `Blind Spots & Missing Sources`.
* **Izolacja:** import `btdr_pro.reporting` w czystym podprocesie nie może ładować `btdr_pro.lifecycle` ani `btdr_pro.traceability`.
* **Pakietowanie:** paczka `reporting-pro` (`core` + `reporting`) w `packaging/build-manifest.json`, weryfikowana przez `bundle-guard` oraz bramki CI (`ruff`, `mypy`, `coverage`).
