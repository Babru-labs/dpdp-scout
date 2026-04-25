"""
Structured file sampler for S3 objects.

Parses CSV, TSV, NDJSON, and JSON-array files into per-column Fields so
the PII classifier gets column-level signal instead of raw concatenated rows.
Falls back to raw-line sampling for unrecognised formats.
"""
import csv
import io
import json
import logging
import re
from typing import List

from app.scanners.base import Field

logger = logging.getLogger(__name__)

# Guard against degenerate wide files flooding the classifier.
_MAX_COLUMNS = 50

# Column name pattern: starts with a letter/underscore, contains only
# letters, digits, underscores, spaces, hyphens.  csv.Sniffer.has_header()
# is unreliable on short names like "id", so we use this instead.
_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_ \-]*$")

_CSV_EXTS = (".csv",)
_TSV_EXTS = (".tsv",)
_NDJSON_EXTS = (".ndjson", ".jsonl")
_JSON_EXTS = (".json",)


def extract_columns(
    content: bytes,
    object_key: str,
    sample_size: int = 100,
) -> List[Field]:
    """
    Parse structured file content into one Field per column/key.

    Detection order: file extension → content sniffing → raw lines.
    Returns [] for empty content.
    """
    if not content:
        return []

    text = content.decode("utf-8", errors="ignore").lstrip("\ufeff")  # strip BOM
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    key_lower = object_key.lower()

    try:
        if key_lower.endswith(_CSV_EXTS):
            return _parse_delimited(lines, sep=",", sample_size=sample_size)
        if key_lower.endswith(_TSV_EXTS):
            return _parse_delimited(lines, sep="\t", sample_size=sample_size)
        if key_lower.endswith(_NDJSON_EXTS):
            return _parse_ndjson(lines, sample_size=sample_size)
        if key_lower.endswith(_JSON_EXTS):
            return _parse_json(text, sample_size=sample_size)
        # Ambiguous extension (.txt, .log, etc.) — sniff content
        return _sniff_and_parse(text, lines, object_key, sample_size)
    except Exception:
        logger.debug("Structured parse failed for %s, using raw lines", object_key)
        return _raw_lines_fallback(lines, object_key, sample_size)


# ---------------------------------------------------------------------------
# Format parsers
# ---------------------------------------------------------------------------

def _parse_delimited(lines: List[str], sep: str, sample_size: int) -> List[Field]:
    """Parse delimiter-separated values into per-column Fields."""
    text = "\n".join(lines)
    reader = list(csv.reader(io.StringIO(text), delimiter=sep))
    if not reader:
        return []

    # Detect a header row: all cells in the first row must look like
    # identifiers (start with letter/underscore, only word chars + spaces).
    # csv.Sniffer.has_header() is unreliable on short names like "id".
    has_header = bool(reader) and all(
        _IDENTIFIER_RE.match(cell.strip())
        for cell in reader[0]
        if cell.strip()
    )

    if has_header:
        headers = [h.strip() for h in reader[0]]
        data_rows = reader[1:]
    else:
        n_cols = max(len(r) for r in reader) if reader else 0
        headers = [f"column_{i}" for i in range(n_cols)]
        data_rows = reader

    headers = headers[:_MAX_COLUMNS]
    fields = []
    for col_idx, col_name in enumerate(headers):
        values = [
            row[col_idx].strip()
            for row in data_rows
            if col_idx < len(row) and row[col_idx].strip()
        ][:sample_size]
        if values:
            fields.append(Field(name=col_name, sample_values=values))

    logger.debug(
        "Delimited parse: %d columns, %d data rows", len(fields), len(data_rows)
    )
    return fields


def _parse_ndjson(lines: List[str], sample_size: int) -> List[Field]:
    """Parse newline-delimited JSON (union of all keys seen across lines)."""
    fields_map: dict[str, List[str]] = {}
    for line in lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            for key, value in obj.items():
                v = str(value).strip() if value is not None else ""
                if v:
                    fields_map.setdefault(key, []).append(v)

    return [
        Field(name=k, sample_values=v[:sample_size])
        for k, v in list(fields_map.items())[:_MAX_COLUMNS]
        if v
    ]


def _parse_json(text: str, sample_size: int) -> List[Field]:
    """Parse a JSON file — array of objects or single object."""
    data = json.loads(text)

    if isinstance(data, list):
        fields_map: dict[str, List[str]] = {}
        for item in data:
            if isinstance(item, dict):
                for key, value in item.items():
                    v = str(value).strip() if value is not None else ""
                    if v:
                        fields_map.setdefault(key, []).append(v)
        return [
            Field(name=k, sample_values=v[:sample_size])
            for k, v in list(fields_map.items())[:_MAX_COLUMNS]
            if v
        ]

    if isinstance(data, dict):
        return [
            Field(name=k, sample_values=[str(v).strip()])
            for k, v in list(data.items())[:_MAX_COLUMNS]
            if v is not None and str(v).strip()
        ]

    # Scalar or unexpected type — fall through to caller's raw-line fallback
    raise ValueError(f"Unexpected JSON root type: {type(data)}")


def _sniff_and_parse(
    text: str, lines: List[str], object_key: str, sample_size: int
) -> List[Field]:
    """
    Content-sniff .txt / .log and other ambiguous extensions.
    Order: NDJSON -> JSON array -> CSV (comma) -> raw lines.
    """
    first = lines[0].strip() if lines else ""

    if first.startswith("{"):
        try:
            result = _parse_ndjson(lines, sample_size)
            if result:
                return result
        except Exception:
            pass

    if first.startswith("["):
        try:
            result = _parse_json(text, sample_size)
            if result:
                return result
        except Exception:
            pass

    if "," in first:
        try:
            result = _parse_delimited(lines, sep=",", sample_size=sample_size)
            if result:
                return result
        except Exception:
            pass

    return _raw_lines_fallback(lines, object_key, sample_size)


def _raw_lines_fallback(
    lines: List[str], object_key: str, sample_size: int
) -> List[Field]:
    """Unsupported format: return raw lines under the file key."""
    logger.info("Unsupported format for %s -- manual review needed", object_key)
    return [Field(name=object_key, sample_values=lines[:sample_size])]
