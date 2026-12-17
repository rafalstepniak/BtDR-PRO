# BtDR-PRO — Dokumentacja modułów rdzenia `core` (`loader.py`, `graph.py`)

Kompletna dokumentacja modułów wczytywania i budowy grafu w rdzeniu **`core`** (`src/btdr_pro/core/`) pakietu **BtDR-PRO**. Obejmuje rolę `loader.py` oraz `graph.py`, obsługę atrybutów i cyklu życia ze specyfikacji **BtDR Framework** (`BDR`, `SDR`, `ADR`, `TDR`) oraz zasady współpracy z modułami wyższych warstw (takimi jak `traceability` oraz przyszłe pakiety **BtDR-PRO**).

---

## 1. Przegląd i rola modułów w `src/btdr_pro/core/`

Moduły `loader.py` oraz `graph.py` stanowią wspólny fundament danych i struktur grafowych dla pakietu **BtDR-PRO**. Zapewniają jednolite parsowanie rekordów decyzyjnych (`BDR`, `SDR`, `ADR`, `TDR`) oraz budowanie i filtrowanie grafu powiązań bez duplikowania tej logiki w poszczególnych skryptach funkcjonalnych.

### Skład opisywanych modułów w `src/btdr_pro/core/`

| Plik modułu | Główna odpowiedzialność | Kluczowe typy i funkcje | Zależności / formaty wejściowe |
| --- | --- | --- | --- |
| `loader.py` | Wczytywanie, parsowanie i normalizacja rekordów decyzyjnych BtDR z katalogu źródłowego | `BtdrRecord`, `parse_record_file`, `load_btdr_records` | `.md`, `.markdown` (frontmatter YAML), `.yaml`, `.yml`, `.json` |
| `graph.py` | Budowa grafu zależności i linii pochodzenia (`TraceabilityGraph`), filtrowanie i klonowanie | `GraphNode`, `GraphEdge`, `TraceabilityGraph`, `build_graph_from_records` | Rekordy (`BtdrRecord` lub słowniki), atrybuty i pola relacji BtDR |

---

## 2. Zgodność ze specyfikacją BtDR Framework

Oba moduły odzwierciedlają model danych i cykl życia zdefiniowany w dokumentacji **BtDR Framework** (`framework-spec.md`, `records-attributes-spec.md`, `bdr-spec.md`, `sdr-spec.md`, `adr-spec.md`, `tdr-spec.md`):

* **Rejestry decyzyjne:** `BDR` (*Business Decision Record*), `SDR` (*System Decision Record*), `ADR` (*Architectural Decision Record*), `TDR` (*Test Decision Record*).
* **Statusy cyklu życia:** `Draft`, `Proposed`, `Accepted`, `Rejected`, `Deprecated`, `Superseded` (z normalizacją wielkości liter).
* **Atrybuty podstawowe i czasowe:** `id`, `type`, `title`, `status`, `date`, `effective_from`, `owners`, `scope`, `layer` oraz `tags`.
* **Pola powiązań i ewolucji:** `implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`, `supersedes`, `superseded_by`, `business_initiatives` oraz `regulatory_refs`.

---

## 3. Szczegółowy opis modułów `core`

### 3.1 `loader.py`

Odpowiada za bezpieczne odnalezienie plików rekordów w katalogu (rekurencyjnie lub płasko), sparsowanie ich zawartości oraz ujednolicenie typów i pól metadanych do postaci obiektów `BtdrRecord`.

#### Kluczowe elementy

* **`BtdrRecord`** — reprezentuje pojedynczy rekord (`id`, `record_type`, `title`, `status`, `date`, `effective_from`, `owners`, `scope`, `layer`, `source_path`, `body`, `metadata`) wraz z metodą `to_dict()`.
* **`parse_record_file(file_path)`** — obsługuje pliki `.md`/`.markdown` z nagłówkiem frontmatter YAML (`--- ... ---`), pliki `.yaml`/`.yml` oraz `.json`; wnioskuje typ rekordu z pola `type`/`record_type` lub prefiksu identyfikatora/nazwy pliku i przypisuje domyślną warstwę (`business`, `system`, `architecture`, `verification`), jeśli nie podano jej wprost.
* **`load_btdr_records(records_dir, recursive=True)`** — waliduje istnienie katalogu i to, czy jest katalogiem (`FileNotFoundError`, `NotADirectoryError`), pomija pliki ukryte (`.`) oraz pliki `readme*`, po czym zwraca listę rekordów posortowaną po `id`.

#### Przykłady użycia

```python
from pathlib import Path
from btdr_pro.core.loader import load_btdr_records, parse_record_file

# Wczytanie wszystkich rekordów ze struktury katalogów
records = load_btdr_records(Path("./records"), recursive=True)
for rec in records:
    print(rec.id, rec.record_type, rec.status, rec.effective_from)

# Parsowanie pojedynczego pliku rekordu
single = parse_record_file(Path("./records/adr/ADR-0001-event-bus.md"))
```

---

### 3.2 `graph.py`

Definiuje struktury grafowe oraz buduje `TraceabilityGraph` na podstawie rekordów zwróconych przez `loader.py` (lub dowolnych obiektów/słowników o zgodnych polach).

#### Kluczowe elementy

* **`GraphNode`** — węzeł grafu (`id`, `record_type`, `status`, `layer`, `scope`, `metadata`) z serializacją `to_dict()`.
* **`GraphEdge`** — krawędź skierowana (`source`, `target`, `relation_type`) z serializacją `to_dict()`.
* **`TraceabilityGraph`** — przechowuje `nodes` oraz `edges` i udostępnia operacje bez mutacji oryginału (po wywołaniu `clone()`):
  * `clone()` — tworzy kopię węzłów, krawędzi oraz słowników metadanych.
  * `keep_only_direct_edges()` — usuwa krawędzie przechodzące przez węzły typu `SDR`.
  * `filter_by_layers(allowed_layers)` — zawęża węzły do wskazanych warstw lub typów rekordów i usuwa krawędzie wiszące.
  * `keep_full_lineage_edges()` — zachowuje pełny zestaw krawędzi pomiędzy pozostałymi węzłami.
  * `filter_nodes(record_types=None, statuses=None, scope=None)` — filtruje węzły po typach, statusach (bez względu na wielkość liter) oraz zakresie/inicjatywie/regulacji/tagu, a następnie usuwa krawędzie wskazujące na usunięte węzły.
* **`build_graph_from_records(records)`** — tworzy unikalne węzły `GraphNode` oraz deduplikowane krawędzie `GraphEdge` na podstawie pól `implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`, `supersedes` i `superseded_by`.

#### Przykłady użycia

```python
from btdr_pro.core.graph import build_graph_from_records
from btdr_pro.core.loader import load_btdr_records

records = load_btdr_records("./records")
graph = build_graph_from_records(records)

# Utworzenie przefiltrowanej kopii grafu dla zaakceptowanych decyzji
subset = graph.clone()
subset.filter_nodes(record_types={"BDR", "ADR"}, statuses={"Accepted"})
print("Węzły:", len(subset.nodes), "Krawędzie:", len(subset.edges))
```

---

## 4. Współpraca z pakietami BtDR-PRO i przepływ pracy

Rdzeń `core` (`loader.py`, `graph.py`) dostarcza wspólne, ustandaryzowane obiekty (`BtdrRecord`, `GraphNode`, `GraphEdge`, `TraceabilityGraph`), dzięki czemu kolejne moduły w ekosystemie **BtDR-PRO** nie muszą powielać parsowania plików ani podstawowej konstrukcji grafu:

1. **Wczytanie danych (`loader.py`):** `load_btdr_records(records_dir)` dostarcza znormalizowane rekordy `BtdrRecord` z frontmattera YAML lub plików JSON/YAML.
2. **Budowa grafu (`graph.py`):** `build_graph_from_records(records)` zamienia rekordy i ich deklaracje relacji w `TraceabilityGraph`.
3. **Współpraca z pakietem `traceability`:** skrypty `build_traceability_graph.py`, `trace_btdr_lineage.py`, `analyze_impact.py` oraz `check_coverage_gaps.py` bazują bezpośrednio na `TraceabilityGraph`, realizując profile, śledzenie zależności, analizę kaskady zmian oraz audyt luk.
4. **Rozszerzalność dla przyszłych pakietów BtDR-PRO:** te same struktury z `core` mogą zasilać kolejne pakiety komercyjne i automatyzacje — na przykład moduły ładu i zgodności (`governance`), cyklu życia i dat wejścia w życie (`lifecycle`), raportowania oraz integracji z potokami CI/CD lub asystentami AI.
