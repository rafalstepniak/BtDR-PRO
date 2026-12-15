#!/usr/bin/env python3
"""Validate BtDR Framework decision records (BDR, SDR, ADR, TDR)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

VALID_TYPES = {"bdr", "sdr", "adr", "tdr"}
VALID_STATUSES = {
    "Draft",
    "Proposed",
    "Accepted",
    "Rejected",
    "Deprecated",
    "Superseded",
}
REQUIRED_BASE_FIELDS = ("id", "type", "title", "status", "date", "owners")
LINK_FIELDS = (
    "implements_bdr",
    "implements_sdr",
    "validates_adr",
    "validates_sdr",
    "validates_bdr",
)
ID_PATTERN = re.compile(r"^(BDR|SDR|ADR|TDR)-(\d{4,})$")
KEBAB_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLACEHOLDER_PATTERN = re.compile(
    r"\[(ID|Title)\]|> \*\*\[(REQUIRED|OPTIONAL|WYMAGANE|OPCJONALNE)\]\*\*"
)


@dataclass
class Issue:
    level: str  # "ERROR" | "WARNING"
    file: str
    record_id: str | None
    message: str


@dataclass
class ParsedRecord:
    path: Path
    frontmatter: dict[str, Any]
    body: str


def parse_markdown_record(file_path: Path, issues: list[Issue]) -> ParsedRecord | None:
    text = file_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "---":
        issues.append(
            Issue("ERROR", str(file_path), None, "Missing opening YAML frontmatter delimiter ('---').")
        )
        return None

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            end_idx = idx
            break

    if end_idx is None:
        issues.append(
            Issue("ERROR", str(file_path), None, "Missing closing YAML frontmatter delimiter ('---').")
        )
        return None

    yaml_raw = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :])

    try:
        data = yaml.safe_load(yaml_raw)
    except yaml.YAMLError as exc:
        issues.append(Issue("ERROR", str(file_path), None, f"YAML syntax error: {exc}"))
        return None

    if not isinstance(data, dict):
        issues.append(Issue("ERROR", str(file_path), None, "YAML frontmatter must be a key-value mapping."))
        return None

    return ParsedRecord(path=file_path, frontmatter=data, body=body)


def is_valid_iso_date(value: Any) -> bool:
    if isinstance(value, date):
        return True
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value.strip())
        return True
    except ValueError:
        return False


def normalize_str_list(
    value: Any,
    field_name: str,
    file_str: str,
    rec_id: str | None,
    issues: list[Issue],
) -> list[str]:
    if value is None or value == "":
        return []
    if not isinstance(value, list):
        issues.append(Issue("ERROR", file_str, rec_id, f"Field '{field_name}' must be a list."))
        return []
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            issues.append(
                Issue("ERROR", file_str, rec_id, f"Items in '{field_name}' must be non-empty strings.")
            )
        else:
            result.append(item.strip())
    return result


def validate_records(
    files: list[Path],
    check_body: bool = False,
) -> tuple[list[Issue], int]:
    issues: list[Issue] = []
    parsed: list[ParsedRecord] = []

    # 1. Parse YAML and validate required and conditional fields
    for path in files:
        record = parse_markdown_record(path, issues)
        if record is None:
            continue

        fm = record.frontmatter
        file_str = str(path)
        raw_id = fm.get("id")
        rec_id = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else None

        for req_field in REQUIRED_BASE_FIELDS:
            val = fm.get(req_field)
            if (
                val is None
                or (isinstance(val, str) and not val.strip())
                or (isinstance(val, list) and len(val) == 0)
            ):
                issues.append(
                    Issue("ERROR", file_str, rec_id, f"Missing or empty required field '{req_field}'.")
                )

        # type
        rec_type = fm.get("type")
        if not isinstance(rec_type, str) or rec_type.strip() not in VALID_TYPES:
            issues.append(
                Issue(
                    "ERROR",
                    file_str,
                    rec_id,
                    f"Invalid 'type': {rec_type!r}. Allowed values: {sorted(VALID_TYPES)}.",
                )
            )
            rec_type_clean = None
        else:
            rec_type_clean = rec_type.strip()

        # id
        if rec_id is None:
            issues.append(Issue("ERROR", file_str, None, "Missing valid record 'id'."))
        else:
            match = ID_PATTERN.match(rec_id)
            if not match:
                issues.append(
                    Issue("ERROR", file_str, rec_id, f"ID '{rec_id}' does not match <TYPE>-<NUMBER>.")
                )
            elif rec_type_clean and match.group(1).lower() != rec_type_clean:
                issues.append(
                    Issue(
                        "ERROR",
                        file_str,
                        rec_id,
                        f"ID prefix '{match.group(1)}' does not match record type '{rec_type_clean}'.",
                    )
                )

        # title
        title = fm.get("title")
        if title is not None and (not isinstance(title, str) or not title.strip()):
            issues.append(Issue("ERROR", file_str, rec_id, "Field 'title' must be a non-empty string."))

        # status
        status = fm.get("status")
        status_clean: str | None = None
        if not isinstance(status, str) or status.strip() not in VALID_STATUSES:
            issues.append(
                Issue(
                    "ERROR",
                    file_str,
                    rec_id,
                    f"Invalid 'status': {status!r}. Allowed values: {sorted(VALID_STATUSES)}.",
                )
            )
        else:
            status_clean = status.strip()

        # date
        dt_val = fm.get("date")
        if dt_val is not None and dt_val != "" and not is_valid_iso_date(dt_val):
            issues.append(
                Issue("ERROR", file_str, rec_id, f"Field 'date' ({dt_val!r}) must use YYYY-MM-DD format.")
            )

        # effective_from
        eff_val = fm.get("effective_from")
        if eff_val is not None and eff_val != "" and not is_valid_iso_date(eff_val):
            issues.append(
                Issue(
                    "ERROR",
                    file_str,
                    rec_id,
                    f"Field 'effective_from' ({eff_val!r}) must use YYYY-MM-DD format or be empty.",
                )
            )
        if status_clean == "Rejected" and eff_val not in (None, ""):
            issues.append(
                Issue(
                    "WARNING",
                    file_str,
                    rec_id,
                    "Record has status 'Rejected', but 'effective_from' is not empty.",
                )
            )

        # owners
        owners = fm.get("owners")
        if owners is not None and not isinstance(owners, list):
            issues.append(Issue("ERROR", file_str, rec_id, "Field 'owners' must be a list."))

        # supersedes / superseded_by
        supersedes = fm.get("supersedes")
        superseded_by = fm.get("superseded_by")
        if supersedes is not None and not isinstance(supersedes, str):
            issues.append(
                Issue("ERROR", file_str, rec_id, "Field 'supersedes' must be a string or null.")
            )
        if superseded_by is not None and not isinstance(superseded_by, str):
            issues.append(
                Issue("ERROR", file_str, rec_id, "Field 'superseded_by' must be a string or null.")
            )

        if status_clean == "Superseded":
            if not isinstance(superseded_by, str) or not superseded_by.strip():
                issues.append(
                    Issue(
                        "ERROR",
                        file_str,
                        rec_id,
                        "Record with status 'Superseded' must specify 'superseded_by'.",
                    )
                )

        # tags (kebab-case)
        tags = normalize_str_list(fm.get("tags"), "tags", file_str, rec_id, issues)
        for tag in tags:
            if not KEBAB_PATTERN.match(tag):
                issues.append(
                    Issue(
                        "WARNING",
                        file_str,
                        rec_id,
                        f"Tag '{tag}' does not follow kebab-case (e.g., 'order-management').",
                    )
                )

        # optional body checks
        if check_body:
            if not re.search(r"^#\s+\S+", record.body, re.MULTILINE):
                issues.append(
                    Issue("WARNING", file_str, rec_id, "Missing top-level H1 heading ('# ...') in body.")
                )
            if PLACEHOLDER_PATTERN.search(record.body):
                issues.append(
                    Issue(
                        "WARNING",
                        file_str,
                        rec_id,
                        "Unfilled template placeholders or guidance markers found in body.",
                    )
                )

        parsed.append(record)

    # 2. ID uniqueness and record lookup
    id_to_records: dict[str, list[ParsedRecord]] = {}
    for rec in parsed:
        raw_id = rec.frontmatter.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            rec_id = raw_id.strip()
            id_to_records.setdefault(rec_id, []).append(rec)

    for rec_id, group in id_to_records.items():
        if len(group) > 1:
            for rec in group:
                issues.append(
                    Issue(
                        "ERROR",
                        str(rec.path),
                        rec_id,
                        f"Duplicate record ID '{rec_id}' (found in {len(group)} files).",
                    )
                )

    known_ids = set(id_to_records.keys())

    # 3. Link consistency and cycle detection in supersedes chains
    for rec in parsed:
        fm = rec.frontmatter
        file_str = str(rec.path)
        raw_id = fm.get("id")
        rec_id = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else None

        for link_field in LINK_FIELDS:
            targets = normalize_str_list(fm.get(link_field), link_field, file_str, rec_id, issues)
            for target_id in targets:
                if target_id not in known_ids:
                    issues.append(
                        Issue(
                            "ERROR",
                            file_str,
                            rec_id,
                            f"Field '{link_field}' references non-existent record '{target_id}'.",
                        )
                    )

        supersedes = fm.get("supersedes")
        if isinstance(supersedes, str) and supersedes.strip():
            sup_id = supersedes.strip()
            if sup_id not in known_ids:
                issues.append(
                    Issue(
                        "ERROR",
                        file_str,
                        rec_id,
                        f"Field 'supersedes' references non-existent record '{sup_id}'.",
                    )
                )

        superseded_by = fm.get("superseded_by")
        if isinstance(superseded_by, str) and superseded_by.strip():
            by_id = superseded_by.strip()
            if by_id not in known_ids:
                issues.append(
                    Issue(
                        "ERROR",
                        file_str,
                        rec_id,
                        f"Field 'superseded_by' references non-existent record '{by_id}'.",
                    )
                )

    for start_id in known_ids:
        visited: set[str] = set()
        curr: str | None = start_id
        while curr and curr in id_to_records:
            if curr in visited:
                issues.append(
                    Issue(
                        "ERROR",
                        str(id_to_records[start_id][0].path),
                        start_id,
                        f"Cycle detected in 'supersedes' chain involving '{curr}'.",
                    )
                )
                break
            visited.add(curr)
            sup = id_to_records[curr][0].frontmatter.get("supersedes")
            curr = sup.strip() if isinstance(sup, str) and sup.strip() else None

    return issues, len(parsed)


def collect_files(paths: list[str], exclude_patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw_path in paths:
        p = Path(raw_path)
        if not p.exists():
            continue
        if p.is_file() and p.suffix.lower() == ".md":
            found.append(p)
        elif p.is_dir():
            found.extend(sorted(p.rglob("*.md")))

    filtered: list[Path] = []
    for f in found:
        f_str = f.as_posix()
        if any(pat in f_str or pat in f.name for pat in exclude_patterns):
            continue
        filtered.append(f)

    return list(dict.fromkeys(filtered))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate YAML frontmatter and cross-references of BtDR records."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        help="Paths to Markdown files or directories containing records (e.g., docs/decisions).",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=["template", "XXXX", "README.md"],
        help="Path or filename substrings to exclude (default: template XXXX README.md).",
    )
    parser.add_argument(
        "--check-body",
        action="store_true",
        help="Also verify a top-level H1 heading and absence of unfilled template placeholders.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings (WARNING) as failures with a non-zero exit code.",
    )
    parser.add_argument(
        "--json-report",
        default=None,
        help="Optional path to write a JSON validation report.",
    )

    args = parser.parse_args()
    files = collect_files(args.paths, args.exclude)

    if not files:
        print("No Markdown files found to validate.", file=sys.stderr)
        return 1

    issues, parsed_count = validate_records(files, check_body=args.check_body)

    errors = [i for i in issues if i.level == "ERROR"]
    warnings = [i for i in issues if i.level == "WARNING"]

    for issue in issues:
        prefix = f"[{issue.level}] {issue.file}"
        if issue.record_id:
            prefix += f" ({issue.record_id})"
        print(f"{prefix}: {issue.message}")

    print(
        f"\nSummary: checked {parsed_count}/{len(files)} files | "
        f"errors: {len(errors)} | warnings: {len(warnings)}"
    )

    if args.json_report:
        report_path = Path(args.json_report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "files_checked": len(files),
            "records_parsed": parsed_count,
            "errors_count": len(errors),
            "warnings_count": len(warnings),
            "issues": [i.__dict__ for i in issues],
        }
        report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
