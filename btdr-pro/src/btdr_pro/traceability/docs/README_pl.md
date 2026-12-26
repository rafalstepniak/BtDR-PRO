# BtDR-PRO — Dokumentacja pakietu `traceability`

Kompletna dokumentacja pakietu **`traceability`** (`Traceability & Impact`, cecha licencyjna `btdr.pro.traceability`, zależność: `core`) w pakiecie **BtDR-PRO**. Obejmuje architekturę modułu, rozdział względem bazowego `btdr-framework`, zgodność ze specyfikacją **BtDR Framework** (`BDR`, `SDR`, `ADR`, `TDR`) oraz opis skryptów w tym pakiecie.

---

## 1. Przegląd i rola pakietu `traceability`

Pakiet `traceability` odpowiada za budowanie, przeglądanie, analizę wpływu oraz audyt kompletności powiązań między rekordami BtDR (`BDR`, `SDR`, `ADR`, `TDR`). Opiera się na wspólnym rdzeniu `src/btdr_pro/core/` (`loader.py`, `graph.py`, `licensing.py`) i **nie dubluje** podstawowych skryptów ze standardowego `btdr-framework` (`generate_btdr_index.py`, `validate_btdr.py`), które pozostają w wersji otwartoźródłowej.

### Skład pakietu w `src/btdr_pro/traceability/`

| Plik modułu | Komenda CLI | Główna odpowiedzialność | Formaty wyjściowe |
| --- | --- | --- | --- |
| `build_traceability_graph.py` | `btdr-pro-graph` | Budowa grafu powiązań z profilami modularnymi (`autonomous`, `direct`, `systems`, `end-to-end`, `all`) i filtrami metadanych | `json`, `dot`, `mermaid` |
| `trace_btdr_lineage.py` | `btdr-pro-lineage` | Śledzenie linii pochodzenia i zależności (`upstream`, `downstream`, `both`) z wykorzystaniem krawędzi grafu i metadanych *(opcjonalnie/roadmapa, jeśli nie ma go w bieżącym drzewie)* | `text`, `json`, `mermaid` |
| `analyze_impact.py` | `btdr-pro-impact` | Analiza kaskady wpływu przy zmianie/unieważnieniu (`modify`, `supersede`, `deprecate`) z wykluczeniem `Rejected` i wykrywaniem przerwanych łańcuchów | `text`, `json`, `markdown` |
| `check_coverage_gaps.py` | `btdr-pro-coverage-gaps` | Audyt luk w pokryciu relacji (`BDR`, `SDR`, `ADR`, `TDR`) dopasowany do profili BtDR oraz weryfikacja następstwa dla rekordów `Superseded` | `text`, `json`, `markdown` |

---

## 2. Wspólny fundament z `core` i model relacji BtDR

Wszystkie skrypty z pakietu `traceability` korzystają ze wspólnych struktur z rdzenia:

* **`btdr_pro.core.loader.load_btdr_records(records_dir)`** — wczytuje i normalizuje rekordy BtDR z katalogu źródłowego.
* **`btdr_pro.core.graph.build_graph_from_records(records)`** — buduje obiekt `TraceabilityGraph` zawierający węzły (`GraphNode`) i krawędzie (`GraphEdge`).
* **`btdr_pro.core.licensing`** — weryfikacja uprawnień do pakietu `traceability` (`btdr.pro.traceability`).

### Obsługiwane relacje i cykl życia (zgodność z `records-attributes-spec.md` i `framework-spec.md`)

Skrypty odczytują zarówno jawne krawędzie grafu (`GraphEdge`), jak i deklaracje z metadanych węzłów (`metadata` / `attributes`):

* **Relacje w górę (`implements_*`):** `implements_bdr` (w `SDR`/`ADR`), `implements_sdr` (w `ADR`).
* **Relacje weryfikujące (`validates_*`):** `validates_bdr`, `validates_sdr`, `validates_adr` (w `TDR`).
* **Relacje ewolucyjne:** `supersedes` (w rekordzie zastępującym) oraz `superseded_by` (oczekiwane w rekordzie ze statusem `Superseded`).
* **Statusy cyklu życia:** `Draft`, `Proposed`, `Accepted`, `Rejected`, `Deprecated`, `Superseded`. `Deprecated` i `Superseded` to dwa niezależne stany końcowe; wycofanie decyzji jako `Deprecated` nie wymaga wskazania następcy. Rozpoczęcie nowego podejścia po wycofaniu wymaga nowego rekordu z własnym cyklem życia.

---

## 3. Szczegółowy opis skryptów pakietu `traceability`

### 3.1 `build_traceability_graph.py` (`btdr-pro-graph`)

Generuje graf powiązań dla całego zbioru rekordów lub wybranego wycinka, zapewniając czyszczenie krawędzi wiszących po filtracji oraz deterministyczne, wolne od kolizji identyfikatory węzłów w formacie `mermaid` (z krótkim sufiksem SHA-256 przy konflikcie nazwy bazowej).

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--profile` — `autonomous` | `direct` | `systems` | `end-to-end` | `all` (domyślnie: `all`).
* `--format` — `json` | `dot` | `mermaid` (domyślnie: `json`).
* `--types` — lista typów rekordów po przecinku (np. `BDR,SDR,ADR,TDR`).
* `--statuses` — lista statusów cyklu życia po przecinku (np. `Draft,Proposed,Accepted,Rejected,Deprecated,Superseded`).
* `--scope` — filtr zakresu przeszukujący pola `scope`, `layer`, `domain`, `system`, `tags`, `business_initiatives`, `regulatory_refs` oraz `owners`.
* `--output` — plik docelowy (domyślnie `stdout`).

#### Profile grafu

* `autonomous` — samodzielne rekordy bez krawędzi między rekordami.
* `direct` — ścieżki bezpośrednie (`BDR`, `ADR`, `TDR`) z pominięciem pośredniczącego `SDR`.
* `systems` — relacje obejmujące warstwy/rekordy systemowe (`BDR`, `SDR`, `ADR`) bez `TDR`.
* `end-to-end` — pełna ścieżka powiązań od intencji biznesowej (`BDR`) przez `SDR`/`ADR` po weryfikację `TDR`.
* `all` — pełny graf przed nałożeniem dodatkowych filtrów.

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

Przeprowadza przechodzenie wszerz (BFS) z ochroną przed cyklami wokół pojedynczego rekordu (`--record-id`), wyznaczając odległość w przeskokach (`depth`) oraz relacje łączące węzły. Łączy krawędzie z `TraceabilityGraph` z relacjami z metadanych (`implements_bdr`, `implements_sdr`, `validates_bdr`, `validates_sdr`, `validates_adr`) i generuje unikalne identyfikatory węzłów w `mermaid`.

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--record-id` *(wymagany)* — identyfikator rekordu początkowego (`[ROOT]`).
* `--direction` — `upstream` | `downstream` | `both` (domyślnie: `both`).
* `--max-depth` — maksymalna liczba przeskoków od rekordu startowego (liczba nieujemna).
* `--format` — `text` | `json` | `mermaid` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).

#### Przykłady użycia

```bash
# Śledzenie zależności w dół maksymalnie na 3 kroki w formacie tekstowym
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id ADR-0014 \
  --direction downstream \
  --max-depth 3

# Diagram Mermaid wokół rekordu w obu kierunkach
python src/btdr_pro/traceability/trace_btdr_lineage.py \
  --records-dir ./records \
  --record-id BDR-0002 \
  --direction both \
  --format mermaid \
  --output ./out/bdr-0002-lineage.mmd
```

---

### 3.3 `analyze_impact.py` (`btdr-pro-impact`)

Symuluje skutki modyfikacji, zastąpienia (`supersede`) lub wycofania (`deprecate`) jednego lub wielu rekordów wzdłuż kaskady zależności potomnych (`downstream`). Uwzględnia również powiązania z metadanych (`implements_*`, `validates_*`), pomija rekordy ze statusem `Rejected` i wykrywa zerwane powiązania (`broken_chains`).

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--record-id` *(wymagany, wielokrotny lub po przecinku)* — jeden lub więcej identyfikatorów rekordów źródłowych.
* `--mode` — `modify` | `supersede` | `deprecate` (domyślnie: `modify`).
* `--max-depth` — maksymalna głębokość kaskady wpływu.
* `--format` — `text` | `json` | `markdown` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).

#### Poziomy ryzyka i przerwane łańcuchy

* `review` — standardowy przegląd rekordu zależnego (np. w trybie `modify` lub dla elementów już wycofanych).
* `high` — w trybie `supersede` lub `deprecate` dla aktywnych rekordów zależnych (innych niż `superseded`, `deprecated`, `retired`).
* `broken_chains` — lista relacji `from -> to`, dla których węzeł docelowy nie występuje w załadowanym grafie.

#### Przykłady użycia

```bash
# Analiza wpływu przy wycofaniu dwóch decyzji architektonicznych (raport Markdown)
python src/btdr_pro/traceability/analyze_impact.py \
  --records-dir ./records \
  --record-id ADR-0010,ADR-0011 \
  --mode deprecate \
  --format markdown \
  --output ./out/impact-adr-0010-0011.md
```

---

### 3.4 `check_coverage_gaps.py` (`btdr-pro-coverage-gaps`)

Audytuje graf pod kątem brakujących powiązań w łańcuchu decyzyjno-projektowym (`BDR`, `SDR`, `ADR`, `TDR`) oraz niekompletnych zastąpień `Superseded`. Pozwala dopasować reguły do profili BtDR (`autonomous`, `direct`, `systems`, `end-to-end`, `custom`), respektuje wyłączenia `autonomous` na poziomie rekordu i wspiera egzekwowanie w CI/CD (`--fail-on-gaps` oraz `strict_errors` w wywołaniach programistycznych).

#### Parametry CLI

* `--records-dir` *(wymagany)* — ścieżka do katalogu z rekordami BtDR.
* `--profile` — `autonomous` | `direct` | `systems` | `end-to-end` | `custom` (domyślnie: `custom`).
* `--bdr-targets` — opcjonalne nadpisanie wymaganych typów docelowych dla `BDR` (np. `SDR,ADR`).
* `--sdr-targets` — opcjonalne nadpisanie wymaganych typów docelowych dla `SDR` (np. `ADR`).
* `--adr-targets` — opcjonalne nadpisanie wymaganych typów docelowych dla `ADR` (np. `TDR`).
* `--format` — `text` | `json` | `markdown` (domyślnie: `text`).
* `--output` — plik docelowy (domyślnie `stdout`).
* `--fail-on-gaps` — zwraca kod wyjścia `1`, jeśli wykryto co najmniej jedną lukę.

#### Domyślne reguły dla profili

* `autonomous` — brak wymogów powiązań między rejestrami (nadal sprawdzane następstwo dla rekordów `Superseded`).
* `direct` — `BDR` wymaga `ADR` (chyba że rekord jest oznaczony jako autonomiczny).
* `systems` — `BDR` wymaga `SDR,ADR`; `SDR` wymaga `ADR`.
* `end-to-end` — kaskada zgodna z BtDR (`BDR` -> `SDR`, `SDR` -> `ADR`, `ADR` -> `TDR`, z obsługą nadpisań), z dopuszczeniem rekordów autonomicznych.
* `custom` — konfigurowalne wartości domyślne (np. `BDR` -> `SDR,ADR`, `ADR` -> `TDR` przy braku nadpisań).

#### Sprawdzane reguły

1. `bdr_missing_downstream_coverage` *(severity: `error` w trybie ścisłym / domyślnym profilu, `warning` po złagodzeniu)* — aktywny rekord `BDR` (inny niż `Rejected`, `Deprecated`, `Superseded`, `retired` lub `autonomous`) nie ma powiązań do wszystkich wymaganych typów.
2. `sdr_missing_downstream_coverage` *(severity: `warning`)* — aktywny rekord `SDR` nie ma powiązań do wszystkich wymaganych typów.
3. `adr_missing_downstream_coverage` *(severity: `warning`)* — aktywny rekord `ADR` nie ma powiązań do wszystkich wymaganych typów.
4. `superseded_record_missing_successor` *(severity: `warning`)* — rekord o statusie `Superseded` nie posiada relacji następstwa (`superseded_by`, `replaced_by`, `supersedes`) ani odpowiedniego wpisu w metadanych. `Deprecated` jest traktowane jako terminalne wycofanie bez wymogu następcy.

#### Przykłady użycia

```bash
# Audyt luk dla profilu end-to-end w CI/CD z blokadą pipeline'u
python src/btdr_pro/traceability/check_coverage_gaps.py \
  --records-dir ./records \
  --profile end-to-end \
  --format markdown \
  --fail-on-gaps
```

---

## 4. Typowy przepływ pracy (workflow) w pakiecie `traceability`

1. **Audyt bieżącego stanu:** uruchom `check_coverage_gaps.py --profile end-to-end --fail-on-gaps`, aby wychwycić brakujące powiązania oraz rekordy `Superseded` bez następcy.
2. **Eksploracja konkretnej decyzji:** użyj `trace_btdr_lineage.py --direction both` (gdy moduł jest włączony), aby zobaczyć skąd wynika rekord i co na nim bazuje.
3. **Symulacja zmiany przed PR/RFC:** uruchom `analyze_impact.py --mode supersede` (lub `deprecate`), aby ocenić rekordy wysokiego ryzyka i ewentualne `broken_chains`.
4. **Generowanie artefaktów wizualnych i danych:** użyj `build_traceability_graph.py` z wybranym profilem (`json` dla dalszych skryptów, `mermaid` lub `dot` do dokumentacji i przeglądów).
