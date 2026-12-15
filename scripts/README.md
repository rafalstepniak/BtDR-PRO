## Automation and Tooling (`scripts/`)

The `scripts/` directory contains Python scripts that support working with BtDR records (`BDR`, `SDR`, `ADR`, `TDR`) locally and in CI/CD pipelines.

### Record Validator (`scripts/validate_btdr.py`)

Validates YAML frontmatter, required and conditional fields, date and ID formats, and cross-record link consistency across the registry.

* **Early error detection before merge:** catches YAML typos, invalid statuses, missing required fields, and broken or cyclic references (`implements_*`, `validates_*`, `supersedes`, `superseded_by`) before changes land on the main branch.
* **Cross-record link consistency:** verifies across all records that referenced IDs exist, IDs are unique, and replacement chains (`supersedes` / `superseded_by`) have no cycles, keeping traceability from business through system and architecture to quality intact during audits and changes.
* **Registry consistency without manual checks:** enforces ID uniqueness and lifecycle rules automatically as the number of decisions grows, reducing stale or conflicting records.
* **Reliable CI/CD automation:** returns clear exit codes (including `--strict` mode and optional JSON reports) so it can act as an automated quality gate on Pull/Merge Requests.

#### Parameters (`validate_btdr.py`)

* `paths` *(positional, required)*: one or more paths to Markdown files or directories containing records (e.g., `docs/decisions`).
* `--exclude [PATTERN ...]`: path or filename substrings to exclude from validation (default: `template`, `XXXX`, `README.md`).
* `--check-body`: also checks that each record body contains a top-level H1 heading (`# ...`) and has no unfilled template placeholders or guidance markers.
* `--strict`: treats `WARNING` issues as failures and exits with code `1`.
* `--json-report PATH`: writes a structured JSON validation report to the specified file path.
* `-h`, `--help`: displays the help message and exits.

### Index Generator (`scripts/generate_btdr_index.py`)

Scans BtDR records and builds a consolidated Markdown index from their YAML metadata.

* **Immediate visibility into decisions and context:** lets the team see active decisions, statuses, links, and owners at a glance without manually updating tables.
* **Order at scale:** keeps the decision registry clear and navigable even when there are dozens or hundreds of records.
* **Single source of truth over manual lists:** prevents hand-maintained lists from drifting out of sync with actual files and metadata in the repository.

#### Parameters (`generate_btdr_index.py`)

* `paths` *(positional, required)*: one or more paths to Markdown files or directories containing records.
* `-o`, `--output PATH`: output Markdown index file path (default: `docs/decisions/INDEX.md`).
* `--exclude [PATTERN ...]`: path or filename substrings to exclude (default: `template`, `XXXX`, `README.md`, `INDEX.md`).
* `-h`, `--help`: displays the help message and exits.

#### Additional CLI Options for `generate_btdr_index.py`

* `--with-graphs` — Automatically generates and overwrites local Mermaid graph files (`<ID>.md`) and adds a `[graph](...)` link only for records that define their own outgoing references (`implements_*`, `validates_*`, `supersedes`).
* `--graphs-dir <dir>` — Target directory for generated Mermaid graph files. Relative paths are resolved against the directory containing `--output` (default: `graphs/` next to `INDEX.md`).
* `--graphs-mode {linked,all}` — Controls which records get a graph file: `linked` (default; only records with outgoing or incoming relationships) or `all` (every valid record).
* `--clean-graphs` — Removes stale `.md` files from the graphs directory that no longer match the current set of generated graphs.

### Record Graph Generator (`scripts/generate_btdr_record_graph.py`)

Generates a focused local Mermaid flowchart for a single BtDR record and its direct incoming and outgoing links (`implements_*`, `validates_*`, `supersedes`, `superseded_by`).

* **Local context without visual clutter:** shows only the selected record and its immediate neighbors, keeping diagrams readable even when a repository has hundreds of decisions.
* **Quick impact and traceability check:** makes it easy to inspect upstream drivers, downstream validations, and replacement links (`supersedes` / `superseded_by`) for a single decision.
* **Easy embedding in docs or reviews:** outputs a ready-to-use `mermaid` Markdown block to stdout or saves it to a target file.

#### Parameters (`generate_btdr_record_graph.py`)

* `record_id` *(positional argument, required)*: identifier of the record around which the graph is built (e.g., `ADR-0009`).
* `paths` *(positional argument, required)*: one or more paths to Markdown record files or directories.
* `--exclude [PATTERN ...]`: path or filename substrings to skip (default: `template`, `XXXX`, `README.md`, `INDEX.md`).
* `--graph-depth N`: maximum number of relation hops around the record in the range `1` to `3` (default: `1`).
* `-o`, `--output PATH`: optional path to save the generated Mermaid block as a Markdown file instead of printing it to the terminal.
* `-h`, `--help`: shows the help message and exits.

### Lineage Tracker (`scripts/trace_btdr_lineage.py`)

Traces the replacement chain (`supersedes` and `superseded_by`) for a specified BtDR record, supporting both a single ID (`str`) and a list of IDs (`list[str]`) in `supersedes` with cycle protection.

* **Full decision evolution view:** shows step-by-step predecessor records replaced by the target record and highlights if it also has newer replacements (`superseded_by`).
* **Multi-record replacement support:** accurately represents cases where one new decision supersedes several earlier records at once.
* **Mermaid diagram export:** prints a `mermaid` block to stdout or writes it to a Markdown file, with optional inclusion of later replacements (`--include-descendants`).

#### Parameters (`trace_btdr_lineage.py`)

* `record_id` *(positional argument, required)*: identifier of the target record (e.g., `BDR-0010`).
* `paths` *(positional argument, required)*: one or more paths to Markdown record files or directories.
* `--exclude [PATTERN ...]`: path or filename substrings to skip (default: `template`, `XXXX`, `README.md`, `INDEX.md`).
* `--mermaid`: prints the Mermaid diagram to standard output (or writes to `-o` / `--output`).
* `--include-descendants`: also includes later replacements (`superseded_by`) if the record was later superseded.
* `-o`, `--output PATH`: optional path to write the generated Mermaid diagram as a Markdown file.
* `-h`, `--help`: shows the help message and exits.

### Usage Examples

```bash
pip install pyyaml

# 1. Validate all records strictly (including body checks and JSON report)
python scripts/validate_btdr.py docs/decisions --check-body --strict --json-report reports/btdr-validation.json

# 2. Validate records while excluding archive or draft folders
python scripts/validate_btdr.py docs/decisions --exclude template XXXX README.md drafts

# 3. Generate the consolidated Markdown index
python scripts/generate_btdr_index.py docs/decisions -o docs/decisions/INDEX.md

# 4. Print a local Mermaid graph for a specific record to stdout
python scripts/generate_btdr_record_graph.py ADR-0009 docs/decisions

# 5. Save an expanded Mermaid graph (2 hops) to a Markdown file
python scripts/generate_btdr_record_graph.py ADR-0009 docs/decisions --graph-depth 2 -o docs/graphs/ADR-0009.md

# 6. Generate Index Together with Per-Record Graphs
python scripts/generate_btdr_index.py docs/decisions -o docs/decisions/INDEX.md --with-graphs --clean-graphs

# 7. Trace replacement lineage for a record in the terminal
python scripts/trace_btdr_lineage.py BDR-0010 docs/decisions

# 8. Export a lineage Mermaid diagram (including later replacements) to a Markdown file
python scripts/trace_btdr_lineage.py BDR-0010 docs/decisions --include-descendants -o docs/lineage/BDR-0010.md
