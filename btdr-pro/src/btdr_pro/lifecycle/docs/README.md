# BtDR-PRO Lifecycle (`btdr_pro.lifecycle`)

File-based lifecycle utilities for BtDR Markdown decision records: frontmatter normalization, controlled supersession, and stale-record detection.

## Architecture & Guarantees

* **Licensing guard:** All CLI entrypoints enforce `require_package("lifecycle", require_signature=not args.allow_unsigned)`.
* **Safe writes:** Mutations use atomic replacement (`mkstemp` in the target directory, `fsync`, `os.replace`) and clean up temporary files on failure.
* **Body preservation:** Frontmatter parsing and serialization keep Markdown body content intact; colons in scalar values are quoted on dump.
* **Dry-run by default:** `sync_frontmatter` and `supersede_record` default to `dry_run=True` (CLI requires `--apply` to persist changes).

## Module Components

| Component | Role | Key Export / CLI |
| --- | --- | --- |
| `__init__.py` | Public module exports | `detect_stale_decisions`, `supersede_record`, `sync_frontmatter`, `validate_transition`, `LifecycleTransitionError` |
| `_frontmatter.py` | Frontmatter split/dump, list normalization, atomic file writes | `atomic_write_text`, `normalize_list_field`, `split_frontmatter`, `dump_frontmatter` |
| `sync_frontmatter.py` | Normalizes `id`, `type`, `status`, and list fields (`owners`, `tags`, `implements_*`, `validates_*`, `supersedes`, `superseded_by`) | `sync_frontmatter(records_dir, *, dry_run=True)` / CLI |
| `supersede_record.py` | Enforces transition rules, marks source `Superseded`, links `superseded_by` / `supersedes` | `supersede_record(...)`, `validate_transition(...)` / CLI |
| `detect_stale_decisions.py` | Flags non-terminal records older than `max_age_days` using `effective_from` or `date` | `detect_stale_decisions(...)` / CLI |

## Allowed Transitions (`supersede_record.py`)

* `draft` -> `proposed`, `rejected`
* `proposed` -> `draft`, `accepted`, `rejected`
* `accepted` -> `superseded`, `deprecated`
* `superseded`, `deprecated`, `rejected` -> terminal (no outgoing transitions; re-running `supersede_record` with the same `successor_id` on an already `Superseded` record is idempotent)

## CLI Usage

```bash
python -m btdr_pro.lifecycle.sync_frontmatter --records-dir ./records --apply
python -m btdr_pro.lifecycle.supersede_record --records-dir ./records --record-id ADR-0001 --successor-id ADR-0002 --require-successor-exists --apply
python -m btdr_pro.lifecycle.detect_stale_decisions --records-dir ./records --max-age-days 180 --as-of 2026-12-29
```

Add `--allow-unsigned` to skip signature verification when permitted by your environment.

All CLI commands print structured JSON to `stdout`, write errors to `stderr`, and return exit code `0` on success or `1` on handled validation, I/O, or licensing errors.

## Python API Usage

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

## Operational Notes & Edge Cases

* **Full directory scan:** Each operation invokes `load_btdr_records(records_dir)` synchronously; parallel CI runs writing to the same directory should avoid concurrent mutations.
* **Frontmatter parser scope:** `_frontmatter.py` supports simple scalars and lists (inline and block), not full YAML features such as multiline blocks (`|`/`>`) or nested mappings.
* **Multi-file supersession:** `supersede_record` writes the source file and successor file atomically one at a time, without a multi-file transaction rollback if the second write fails.
* **Stale detection dates:** `detect_stale_decisions` uses `date.today()` when `--as-of` is omitted, truncates date strings to `[:10]`, skips records with missing or invalid `effective_from`/`date`, and excludes `autonomous: true` records unless `--include-autonomous` is set.
