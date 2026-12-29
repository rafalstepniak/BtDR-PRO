# BtDR-PRO Lifecycle (`btdr_pro.lifecycle`)

Moduł narzędzi plikowych do obsługi cyklu życia rekordów decyzyjnych BtDR w Markdownie: normalizacji frontmatter, kontrolowanego zastępowania decyzji (`supersede`) oraz wykrywania przestarzałych rekordów.

## Architektura i gwarancje

* **Licencjonowanie:** Wszystkie wejścia CLI wywołują `require_package("lifecycle", require_signature=not args.allow_unsigned)`.
* **Bezpieczny zapis:** Zmiany na dysku są atomowe (`mkstemp` w katalogu docelowym, `fsync`, `os.replace`) z usuwaniem pliku tymczasowego przy błędzie.
* **Zachowanie treści:** Parser i serializer frontmatter nie modyfikują treści Markdown; wartości skalarne z dwukropkiem są cytowane przy zapisie.
* **Domyślny `dry_run`:** `sync_frontmatter` oraz `supersede_record` mają `dry_run=True` (CLI wymaga flagi `--apply`, aby zapisać zmiany).

## Składniki modułu

| Komponent | Rola | Eksport / CLI |
| --- | --- | --- |
| `__init__.py` | Publiczne eksporty pakietu | `detect_stale_decisions`, `supersede_record`, `sync_frontmatter`, `validate_transition`, `LifecycleTransitionError` |
| `_frontmatter.py` | Podział/zapis frontmatter, normalizacja list, zapis atomowy | `atomic_write_text`, `normalize_list_field`, `split_frontmatter`, `dump_frontmatter` |
| `sync_frontmatter.py` | Normalizuje `id`, `type`, `status` oraz pola listowe (`owners`, `tags`, `implements_*`, `validates_*`, `supersedes`, `superseded_by`) | `sync_frontmatter(records_dir, *, dry_run=True)` / CLI |
| `supersede_record.py` | Waliduje przejścia, ustawia `Superseded`, wiąże `superseded_by` i `supersedes` | `supersede_record(...)`, `validate_transition(...)` / CLI |
| `detect_stale_decisions.py` | Wykrywa rekordy nie-terminalne starsze niż `max_age_days` na bazie `effective_from` lub `date` | `detect_stale_decisions(...)` / CLI |

## Dozwolone przejścia (`supersede_record.py`)

* `draft` -> `proposed`, `rejected`
* `proposed` -> `draft`, `accepted`, `rejected`
* `accepted` -> `superseded`, `deprecated`
* `superseded`, `deprecated`, `rejected` -> stany terminalne (brak przejść wychodzących; ponowne wywołanie `supersede_record` z tym samym `successor_id` dla rekordu już `Superseded` jest idempotentne)

## Użycie CLI

```bash
python -m btdr_pro.lifecycle.sync_frontmatter --records-dir ./records --apply
python -m btdr_pro.lifecycle.supersede_record --records-dir ./records --record-id ADR-0001 --successor-id ADR-0002 --require-successor-exists --apply
python -m btdr_pro.lifecycle.detect_stale_decisions --records-dir ./records --max-age-days 180 --as-of 2026-12-29
```

Flaga `--allow-unsigned` pomija weryfikację podpisu, jeśli dopuszcza to środowisko.

Wszystkie polecenia CLI wypisują JSON na `stdout`, błędy kierują na `stderr` i zwracają kod wyjścia `0` przy powodzeniu lub `1` przy obsłużonym błędzie walidacji, I/O albo licencji.

## Użycie API w Pythonie

```python
from datetime import date
from pathlib import Path

from btdr_pro.lifecycle import (
    LifecycleTransitionError,
    detect_stale_decisions,
    supersede_record,
    sync_frontmatter,
)

records_dir = Path("./records")
sync_report = sync_frontmatter(records_dir, dry_run=True)
stale_report = detect_stale_decisions(
    records_dir,
    max_age_days=180,
    as_of=date(2026, 12, 29),
)

try:
    supersede_report = supersede_record(
        records_dir,
        "ADR-0001",
        "ADR-0002",
        dry_run=True,
        require_successor_exists=True,
    )
except LifecycleTransitionError as exc:
    raise SystemExit(str(exc)) from exc
```

## Uwagi operacyjne i przypadki brzegowe

* **Pełne skanowanie katalogu:** Każda funkcja wywołuje `load_btdr_records(records_dir)` synchronicznie; przy równoległych uruchomieniach w CI należy unikać jednoczesnych zapisów do tego samego katalogu.
* **Zakres parsera frontmatter:** `_frontmatter.py` obsługuje proste skalary i listy (inline oraz blokowe), bez pełnego YAML (np. wieloliniowe bloki `|`/`>` lub zagnieżdżone mapy).
* **Zapis wieloplikowy w `supersede_record`:** Plik źródłowy i plik następcy są zapisywane atomowo pojedynczo — brak transakcji wieloplikowej i rollbacku, jeśli drugi zapis zakończy się błędem.
* **Daty w `detect_stale_decisions`:** Gdy brakuje `--as-of`, używane jest `date.today()`; daty są ucinane do `[:10]`, rekordy bez poprawnego `effective_from`/`date` są pomijane, a rekordy z `autonomous: true` wymagają flagi `--include-autonomous`.
