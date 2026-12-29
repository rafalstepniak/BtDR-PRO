# Raportowanie BtDR-PRO (`btdr_pro.reporting`)

Moduł raportowania zarządczego i delivery dla **BtDR-PRO**. Agreguje opcjonalne, znormalizowane dane wejściowe (JSON / `dict`) z `governance`, `lifecycle` oraz `traceability` do jednego obiektu `ReportSummary` (JSON + Markdown) — bez modyfikacji plików źródłowych i bez sprzężenia importowego z sąsiednimi modułami.

## Cel biznesowy i granice MVP

* **Odbiorcy:** Zarząd, PM-owie portfela/delivery oraz liderzy inicjatyw.
* **Wartość:** Jeden powtarzalny obraz zgodności z politykami (`block`/`warn`/`pass`), sygnałów cyklu życia (`stale`, `superseded`) oraz pokrycia śledzalności (`gaps`, `coverage_pct`).
* **Świadomie poza zakresem MVP:** brak ponownej ewaluacji reguł, brak silnika PDF/HTML, brak importów z `btdr_pro.lifecycle` oraz `btdr_pro.traceability`.

## Architektura i przepływ stanów

```mermaid
stateDiagram-v2
    [*] --> Empty: brak wsadów
    Empty --> Partial: 1+ źródło (np. tylko governance)
    Partial --> Complete: governance + lifecycle + traceability
    Complete --> Blocked: governance.status == "block" lub governance_block > 0
    Partial --> Blocked: governance.status == "block" lub governance_block > 0
```

### Struktura modułu

* `__init__.py` — publiczne eksporty: `ReportInput`, `ReportSummary`, `build_report`.
* `contracts.py` — niezmienne kontrakty wejścia/wyjścia z jawną walidacją typów (`TypeError` przy złym kształcie).
* `generator.py` — czysta agregacja, liczniki KPI, ostrzeżenia o brakach, przycięta lista `top_findings` i renderowanie Markdown.
* `cli.py` — CLI chronione licencją (`require_package("reporting", require_signature=not args.allow_unsigned)`).

## Kontrakty danych

### Wejście: `ReportInput`

* `governance: dict[str, Any] | None = None` — oczekiwane klucze: `status`, `findings` (lista słowników z `record_id`, `rule`, `severity`, `message`).
* `lifecycle: dict[str, Any] | None = None` — opcjonalne liczby całkowite `>= 0`: `stale_count`, `superseded_count`.
* `traceability: dict[str, Any] | None = None` — opcjonalne liczby całkowite `>= 0`: `gaps_count`, `coverage_pct`.

### Wyjście: `ReportSummary`

* `status`: `"empty" | "partial" | "pass" | "warn" | "block"`
* `exit_code`: `0` lub `1`
* `sources_present` / `sources_missing`
* `warnings`: jawne komunikaty o brakujących opcjonalnych źródłach
* `counts`: `governance_block`, `governance_warn`, `lifecycle_stale`, `lifecycle_superseded`, `traceability_gaps`, `traceability_coverage_pct`
* `top_findings`: lista ograniczona parametrem `max_top_findings`
* `markdown`: raport w formacie Markdown

## Uruchomienie z CLI

```bash
python -m btdr_pro.reporting.cli \
  --governance artifacts/governance.json \
  --lifecycle artifacts/lifecycle.json \
  --traceability artifacts/traceability.json \
  --format md \
  --max-top-findings 10 \
  --allow-unsigned
```

### Kody wyjścia i zabezpieczenia

* `block` (albo błędne wejście / brak licencji): kod wyjścia `1`.
* `warn`: domyślnie kod `0`; z flagą `--fail-on-warn` zwraca `1`.
* `partial` / `empty` / `pass`: kod wyjścia `0`.
* Brak licencji przy `require_signature=True` podnosi `LicenseError`.

## KPI i wymagania niefunkcjonalne (NFR)

* **Degradacja:** brak opcjonalnego wsadu skutkuje statusem `partial` lub `empty` i wpisywaniem w `warnings`, a nie awarią procesu.
* **Izolacja:** import `btdr_pro.reporting` w czystym podprocesie nie może ładować `btdr_pro.lifecycle` ani `btdr_pro.traceability`.
* **Pakietowanie:** paczka `reporting-pro` (`core` + `reporting`) w `packaging/build-manifest.json`.
