"""Shared frontmatter parsing, serialization, and atomic file helpers."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically writes text to target using a temp file in the same directory."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def normalize_list_field(value: Any) -> list[str]:
    """Normalizes scalar/list values into a deduplicated list of non-empty strings."""
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for item in value:
            if item is not None:
                cleaned = str(item).strip()
                if cleaned and cleaned not in out:
                    out.append(cleaned)
        return out
    cleaned = str(value).strip()
    return [cleaned] if cleaned else []


def _parse_inline_list(raw_value: str) -> list[str]:
    inner = raw_value.strip()[1:-1].strip()
    if not inner:
        return []
    return [part.strip().strip('"').strip("'") for part in inner.split(",") if part.strip()]


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def split_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    """Splits Markdown YAML frontmatter from body without altering body text."""
    lines = raw_text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, raw_text

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, raw_text

    fm_lines = lines[1:end_idx]
    body = "".join(lines[end_idx + 1 :])
    data: dict[str, Any] = {}
    current_key: str | None = None

    for raw in fm_lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key is not None:
            item = _strip_quotes(stripped[2:].strip())
            existing = data.get(current_key)
            if not isinstance(existing, list):
                data[current_key] = []
            data[current_key].append(item)
            continue
        if ":" in raw:
            key, val = raw.split(":", 1)
            key = key.strip()
            val_clean = val.strip()
            current_key = key
            if val_clean == "":
                data[key] = []
            elif val_clean.startswith("[") and val_clean.endswith("]"):
                data[key] = _parse_inline_list(val_clean)
            elif val_clean.lower() in {"true", "false"}:
                data[key] = val_clean.lower() == "true"
            elif val_clean.lower() in {"null", "~"}:
                data[key] = None
            else:
                data[key] = _strip_quotes(val_clean)

    return data, body


def _format_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if ":" in text and not (len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}):
        escaped = text.replace('"', '\\"')
        return f'"{escaped}"'
    return text


def dump_frontmatter(data: dict[str, Any], body: str) -> str:
    """Serializes frontmatter dict and preserves the Markdown body verbatim."""
    out_lines = ["---"]
    for key, val in data.items():
        if isinstance(val, list):
            if not val:
                out_lines.append(f"{key}: []")
            else:
                out_lines.append(f"{key}:")
                for item in val:
                    out_lines.append(f"  - {_format_scalar(item)}")
        else:
            out_lines.append(f"{key}: {_format_scalar(val)}")
    out_lines.append("---")
    header = "\n".join(out_lines) + "\n"
    if not body:
        return header
    return header + (body if body.startswith("\n") else "\n" + body)
