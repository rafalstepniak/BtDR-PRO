# Dokumentacja pakietu `traceability` (BtDR-PRO)

Kompletna dokumentacja pakietu **`traceability`** (`Traceability & Impact`, cecha licencyjna `btdr.pro.traceability`, zależność: `core`) w pakiecie **BtDR-PRO**. Obejmuje architekturę modułu, rozdział względem bazowego `btdr-framework` oraz pełny opis wszystkich skryptów w tym pakiecie.

---

## 1. Przegląd i rola pakietu `traceability`

Pakiet `traceability` odpowiada za budowanie, przeglądanie, analizę wpływu oraz audyt kompletności powiązań między rekordami BtDR (np. `BDR`, `SDR`, `ADR`, `TDR`). Opiera się na wspólnym rdzeniu `src/btdr_pro/core/` (`loader.py`, `graph.py`, `licensing.py`) i **nie dubluje** prostych skryptów ze standardowego `btdr-framework` (`generate_btdr_index.py`, `validate_btdr.py`), które pozostają w wersji otwartoźródłowej.

### Skład pakietu w `src/btdr_pro/traceability/`

| Plik modułu | Komenda CLI | Główna odpowiedzialność | Formaty wyjściowe |
| --- | --- | --- | --- |
| `build_traceability_graph.py` | `btdr-pro-graph` | Budowa grafu powiązań z obsługą profili (`direct`, `systems`, `end-to-end`, `all`) i filtrów | `json`, `dot`, `mermaid` |
| `trace_btdr_lineage.py` | `btdr-pro-lineage` | Śledzenie linii pochodzenia i zależności (`upstream`, `downstream`, `both`) wokół wybranego rekordu | `text`, `json`, `mermaid` |
| `analyze_impact.py` | `btdr-pro-impact` | Analiza kaskady wpływu przy zmianie/unieważnieniu (`modify`, `supersede`, `deprecate`) i wykrywanie przerwanych łańcuchów | `text`, `json`, `markdown` |
| `check_coverage_gaps.py` | `btdr-pro-coverage-gaps` | Audyt luk w pokryciu relacji (`BDR` bez `SDR`/`ADR`, `ADR` bez `TDR`, wycofane rekordy bez następcy) | `text`, `json`, `markdown` |

---

## 2. Wspólny fundament z `core`

Wszystkie skrypty z pakietu `traceability` korzystają z tych samych struktur danych:

* **`btdr_pro.core.loader.load_btdr_records(records_dir)`** — wczytuje i normalizuje rekordy BtDR z katalogu źródłowego.
* **`btdr_pro.core.graph.build_graph_from_records(records)`** — buduje obiekt `TraceabilityGraph` zawierający węzły (`GraphNode`: `id`, `record_type`, `status` oraz atrybuty warstwy/zakresu) i krawędzie (`GraphEdge`: `source`, `target`, `relation_type`).
* **`btdr_pro.core.licensing`** — weryfikacja uprawnień do pakietu `traceability` (`btdr.pro.traceability`).

---

## 3. Szczegółowy opis skryptów pakietu `traceability`

### 3.1 `build_traceability_graph.py` (`btdr-pro-graph`)

Generuje graf powiązań dla całego zbioru rekordów lub wybranego wycinka, łącząc dotychczasową funkcję generowania grafu rekordów z profilami widoku, filtrami atrybutowymi oraz eksportem do narzędzi wizualizacji i przetwarzania.

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--profile` — `direct` | `systems` | `end-to-end` | `all` (domyślnie: `all`).
* `--format` — `json` | `dot` | `mermaid` (domyślnie: `json`).
* `--types` — lista typów rekordów po przecinku (np. `BDR,ADR,TDR`).
* `--statuses` — lista statusów po przecinku (np. `Accepted,Proposed`).
* `--scope` — filtr zakresu, systemu lub inicjatywy.
* `--output` — plik docelowy (domyślnie `stdout`).

#### Profile grafu

* `direct` — wyłącznie bezpośrednie relacje sąsiednie (`keep_only_direct_edges`).
* `systems` — zawężenie do warstw `system`, `component`, `service`.
* `end-to-end` — pełna ścieżka powiązań (`keep_full_lineage_edges`).
* `all` — pełny graf przed nałożeniem filtrów atrybutowych.

#### Przykłady użycia

```bash
# Eksport pełnego grafu w formacie JSON do pliku
python src/btdr_pro/traceability/build_traceability_graph.py \
  --records-dir ./records \
  --profile all \
  --format json \
  --output ./out/traceability-graph.json

# Diagram Mermaid dla profilu end-to-end wyłącznie dla zaakceptowanych BDR i ADR
python src/btdr_pro/traceability/build_traceability_graph.py \
  --records-dir ./records \
  --profile end-to-end \
  --types BDR,ADR \
  --statuses Accepted \
  --format mermaid
```

---

### 3.2 `trace_btdr_lineage.py` (`btdr-pro-lineage`)

Przeprowadza przechodzenie wszerz (BFS) z ochroną przed cyklami wokół pojedynczego rekordu (`--record-id`), wyznaczając odległość w przeskokach (`depth`) oraz relacje łączące węzły.

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--record-id` *(wymagany)* — identyfikator rekordu początkowego (`[ROOT]`).
* `--direction` — `upstream` | `downstream` | `both` (domyślnie: `both`).
* `--max-depth` — maksymalna liczba przeskoków od rekordu startowego (liczba nieujemna).
* `--format` — `text` | `json` | `mermaid` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).

#### Kierunki przechodzenia

* `downstream` — krawędzie wychodzące (`source -> target`): elementy zależne lub rozwijające wskazany rekord.
* `upstream` — krawędzie przychodzące (`source -> target`, gdzie `target` to bieżący węzeł): elementy nadrzędne lub źródłowe.
* `both` — pełne otoczenie rekordu w obu kierunkach.

#### Przykłady użycia

```bash
# Śledzenie zależności w dół maksymalnie na 3 kroki w formacie tekstowym
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id ADR-014 \
  --direction downstream \
  --max-depth 3

# Diagram Mermaid wokół rekordu w obu kierunkach
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id BDR-002 \
  --direction both \
  --format mermaid \
  --output ./out/bdr-002-lineage.mmd
```

---

### 3.3 `analyze_impact.py` (`btdr-pro-impact`)

Symuluje skutki modyfikacji, zastąpienia (`supersede`) lub wycofania (`deprecate`) jednego lub wielu rekordów wzdłuż kaskady zależności potomnych (`downstream`). Wykrywa również zerwane powiązania (`broken_chains`), gdy krawędź wskazuje na nieistniejący w grafie węzeł docelowy.

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--record-id` *(wymagany, wielokrotny lub po przecinku)* — jeden lub więcej identyfikatorów rekordów źródłowych.
* `--mode` — `modify` | `supersede` | `deprecate` (domyślnie: `modify`).
* `--max-depth` — maksymalna głębokość kaskady wpływu.
* `--format` — `text` | `json` | `markdown` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).

#### Poziomy ryzyka i przerwane łańcuchy

* `review` — standardowy przegląd rekordu zależnego (np. w trybie `modify` lub dla elementów już wycofanych).
* `high` — w trybie `supersede` lub `deprecate` dla rekordów zależnych, które nie mają statusu `superseded`, `deprecated` ani `retired` (ryzyko utraty spójności lub osierocenia).
* `broken_chains` — lista relacji `from -> to`, dla których węzeł docelowy nie występuje w załadowanym grafie.

#### Przykłady użycia

```bash
# Analiza wpływu przy wycofaniu dwóch decyzji architektonicznych (raport Markdown)
python src/btdr_pro/traceability/analyze_impact.py \
  --records-dir ./records \
  --record-id ADR-010,ADR-011 \
  --mode deprecate \
  --format markdown \
  --output ./out/impact-adr-010-011.md
```

---

### 3.4 `check_coverage_gaps.py` (`btdr-pro-coverage-gaps`)

Audytuje graf pod kątem brakujących powiązań w łańcuchu decyzyjno-projektowym oraz niekompletnych wycofań rekordów. Pozwala egzekwować reguły w potokach CI/CD poprzez flagę `--fail-on-gaps`.

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--bdr-targets` — wymagane typy rekordów docelowych dla aktywnych `BDR` po przecinku (domyślnie: `SDR,ADR`).
* `--adr-targets` — wymagane typy rekordów docelowych dla aktywnych `ADR` po przecinku (domyślnie: `TDR`).
* `--format` — `text` | `json` | `markdown` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).
* `--fail-on-gaps` — zwraca kod wyjścia `1`, jeśli wykryto co najmniej jedną lukę.

#### Sprawdzane reguły

1. `bdr_missing_downstream_coverage` *(severity: `error`)* — aktywny rekord `BDR` nie ma krawędzi do wszystkich typów z `--bdr-targets`.
2. `adr_missing_downstream_coverage` *(severity: `warning`)* — aktywny rekord `ADR` nie ma krawędzi do wszystkich typów z `--adr-targets`.
3. `retired_record_missing_successor` *(severity: `error`)* — rekord o statusie `superseded` lub `deprecated` nie posiada relacji wskazującej następcę (`superseded_by`, `replaced_by`, `supersedes` lub relacji zawierającej `supersed`/`replac`).

#### Przykłady użycia

```bash
# Audyt luk w CI/CD z blokadą pipeline'u przy wykryciu dowolnej luki
python src/btdr_pro/traceability/check_coverage_gaps.py \
  --records-dir ./records \
  --bdr-targets SDR,ADR \
  --adr-targets TDR \
  --format markdown \
  --fail-on-gaps
```

---

## 4. Typowy przepływ pracy (workflow) w pakiecie `traceability`

1. **Audyt bieżącego stanu:** uruchom `check_coverage_gaps.py --fail-on-gaps`, aby wychwycić brakujące powiązania `BDR -> SDR/ADR`, `ADR -> TDR` oraz wycofane rekordy bez następcy.
2. **Eksploracja konkretnej decyzji:** użyj `trace_btdr_lineage.py --direction both`, aby zobaczyć skąd wynika rekord i co na nim bazuje.
3. **Symulacja zmiany przed PR/RFC:** uruchom `analyze_impact.py --mode supersede` (lub `deprecate`), aby ocenić rekordy wysokiego ryzyka i ewentualne `broken_chains`.
4. **Generowanie artefaktów wizualnych i danych:** użyj `build_traceability_graph.py` (`json` dla dalszych skryptów, `mermaid` lub `dot` do dokumentacji i przeglądów).
