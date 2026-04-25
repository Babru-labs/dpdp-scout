"""
Tests for app/scanners/structured_sampler.py — per-column S3 field extraction.

All test data uses realistic Indian PII values so integration with the
classifier can be verified end-to-end in the smoke test.
"""
import json

import pytest

from app.scanners.structured_sampler import extract_columns
from app.scanners.base import Field


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _field(name: str, *values: str) -> Field:
    return Field(name=name, sample_values=list(values))


def _names(fields):
    return [f.name for f in fields]


def _values(fields, name: str):
    for f in fields:
        if f.name == name:
            return f.sample_values
    return None


# ---------------------------------------------------------------------------
# CSV — with header
# ---------------------------------------------------------------------------

CSV_WITH_HEADER = b"""\
id,aadhaar_number,pan_number,mobile,full_name,email
1,2345 6789 0123,ABCDE1234F,+91 9876543210,Amit Kumar,amit@example.com
2,3456 7890 1234,BCDFE2345G,+91 8765432109,Priya Sharma,priya@example.com
3,4567 8901 2345,CDEFG3456H,+91 7654321098,Rahul Singh,rahul@example.com
"""


class TestCSVWithHeader:
    def test_returns_one_field_per_column(self):
        fields = extract_columns(CSV_WITH_HEADER, "users.csv")
        assert _names(fields) == ["id", "aadhaar_number", "pan_number", "mobile", "full_name", "email"]

    def test_aadhaar_values_extracted(self):
        fields = extract_columns(CSV_WITH_HEADER, "users.csv")
        vals = _values(fields, "aadhaar_number")
        assert vals == ["2345 6789 0123", "3456 7890 1234", "4567 8901 2345"]

    def test_pan_values_extracted(self):
        fields = extract_columns(CSV_WITH_HEADER, "users.csv")
        vals = _values(fields, "pan_number")
        assert vals == ["ABCDE1234F", "BCDFE2345G", "CDEFG3456H"]

    def test_mobile_values_extracted(self):
        fields = extract_columns(CSV_WITH_HEADER, "users.csv")
        vals = _values(fields, "mobile")
        assert vals[0] == "+91 9876543210"

    def test_sample_size_respected(self):
        fields = extract_columns(CSV_WITH_HEADER, "users.csv", sample_size=2)
        vals = _values(fields, "aadhaar_number")
        assert len(vals) == 2


# ---------------------------------------------------------------------------
# CSV — no header row (use column_N names)
# ---------------------------------------------------------------------------

CSV_NO_HEADER = b"""\
2345 6789 0123,ABCDE1234F,+91 9876543210
3456 7890 1234,BCDFE2345G,+91 8765432109
4567 8901 2345,CDEFG3456H,+91 7654321098
"""


class TestCSVNoHeader:
    def test_generates_column_n_names(self):
        fields = extract_columns(CSV_NO_HEADER, "raw.csv")
        assert _names(fields) == ["column_0", "column_1", "column_2"]

    def test_values_correctly_assigned(self):
        fields = extract_columns(CSV_NO_HEADER, "raw.csv")
        assert _values(fields, "column_0")[0] == "2345 6789 0123"
        assert _values(fields, "column_1")[0] == "ABCDE1234F"


# ---------------------------------------------------------------------------
# CSV — quoted strings with embedded commas
# ---------------------------------------------------------------------------

CSV_QUOTED = b"""\
name,address,aadhaar
"Singh, Rahul","123, MG Road, Mumbai",2345 6789 0123
"Sharma, Priya","456, Nehru Place, Delhi",3456 7890 1234
"""


class TestCSVQuotedFields:
    def test_comma_in_name_not_split(self):
        fields = extract_columns(CSV_QUOTED, "data.csv")
        vals = _values(fields, "name")
        assert "Singh, Rahul" in vals

    def test_address_with_commas_not_split(self):
        fields = extract_columns(CSV_QUOTED, "data.csv")
        vals = _values(fields, "address")
        assert "123, MG Road, Mumbai" in vals

    def test_aadhaar_still_parsed(self):
        fields = extract_columns(CSV_QUOTED, "data.csv")
        vals = _values(fields, "aadhaar")
        assert vals == ["2345 6789 0123", "3456 7890 1234"]


# ---------------------------------------------------------------------------
# TSV
# ---------------------------------------------------------------------------

TSV_DATA = b"aadhaar\tpan\n2345 6789 0123\tABCDE1234F\n3456 7890 1234\tBCDFE2345G\n"


class TestTSV:
    def test_tab_separated_columns(self):
        fields = extract_columns(TSV_DATA, "data.tsv")
        assert _names(fields) == ["aadhaar", "pan"]

    def test_tsv_values(self):
        fields = extract_columns(TSV_DATA, "data.tsv")
        assert _values(fields, "aadhaar") == ["2345 6789 0123", "3456 7890 1234"]


# ---------------------------------------------------------------------------
# NDJSON — consistent keys
# ---------------------------------------------------------------------------

NDJSON_DATA = "\n".join([
    json.dumps({"aadhaar": "2345 6789 0123", "pan": "ABCDE1234F", "mobile": "+91 9876543210"}),
    json.dumps({"aadhaar": "3456 7890 1234", "pan": "BCDFE2345G", "mobile": "+91 8765432109"}),
    json.dumps({"aadhaar": "4567 8901 2345", "pan": "CDEFG3456H", "mobile": "+91 7654321098"}),
]).encode()


class TestNDJSON:
    def test_returns_one_field_per_key(self):
        fields = extract_columns(NDJSON_DATA, "events.ndjson")
        assert set(_names(fields)) == {"aadhaar", "pan", "mobile"}

    def test_aadhaar_values(self):
        fields = extract_columns(NDJSON_DATA, "events.ndjson")
        assert _values(fields, "aadhaar") == [
            "2345 6789 0123", "3456 7890 1234", "4567 8901 2345"
        ]

    def test_jsonl_extension_also_works(self):
        fields = extract_columns(NDJSON_DATA, "events.jsonl")
        assert set(_names(fields)) == {"aadhaar", "pan", "mobile"}


# ---------------------------------------------------------------------------
# NDJSON — inconsistent keys (union of all keys seen)
# ---------------------------------------------------------------------------

NDJSON_INCONSISTENT = "\n".join([
    json.dumps({"aadhaar": "2345 6789 0123", "pan": "ABCDE1234F"}),
    json.dumps({"aadhaar": "3456 7890 1234", "email": "user@example.com"}),
    json.dumps({"mobile": "+91 9876543210", "pan": "BCDFE2345G"}),
]).encode()


class TestNDJSONInconsistentKeys:
    def test_union_of_all_keys(self):
        fields = extract_columns(NDJSON_INCONSISTENT, "mixed.ndjson")
        assert set(_names(fields)) == {"aadhaar", "pan", "email", "mobile"}

    def test_partial_keys_still_collected(self):
        fields = extract_columns(NDJSON_INCONSISTENT, "mixed.ndjson")
        # email appears in only one record
        assert _values(fields, "email") == ["user@example.com"]
        # pan appears in two records
        assert len(_values(fields, "pan")) == 2


# ---------------------------------------------------------------------------
# JSON array of objects
# ---------------------------------------------------------------------------

JSON_ARRAY = json.dumps([
    {"aadhaar": "2345 6789 0123", "pan": "ABCDE1234F"},
    {"aadhaar": "3456 7890 1234", "pan": "BCDFE2345G"},
]).encode()


class TestJSONArray:
    def test_returns_per_key_fields(self):
        fields = extract_columns(JSON_ARRAY, "records.json")
        assert set(_names(fields)) == {"aadhaar", "pan"}

    def test_values_collected(self):
        fields = extract_columns(JSON_ARRAY, "records.json")
        assert _values(fields, "aadhaar") == ["2345 6789 0123", "3456 7890 1234"]


# ---------------------------------------------------------------------------
# Single JSON object
# ---------------------------------------------------------------------------

JSON_SINGLE = json.dumps({
    "aadhaar": "2345 6789 0123",
    "pan": "ABCDE1234F",
    "mobile": "+91 9876543210",
}).encode()


class TestJSONSingleObject:
    def test_each_key_becomes_a_field(self):
        fields = extract_columns(JSON_SINGLE, "record.json")
        assert set(_names(fields)) == {"aadhaar", "pan", "mobile"}

    def test_single_value_per_field(self):
        fields = extract_columns(JSON_SINGLE, "record.json")
        assert _values(fields, "aadhaar") == ["2345 6789 0123"]


# ---------------------------------------------------------------------------
# Content sniffing — .txt files
# ---------------------------------------------------------------------------

class TestContentSniffing:
    def test_txt_ndjson_content(self):
        data = "\n".join([
            json.dumps({"aadhaar": "2345 6789 0123", "pan": "ABCDE1234F"}),
            json.dumps({"aadhaar": "3456 7890 1234", "pan": "BCDFE2345G"}),
        ]).encode()
        fields = extract_columns(data, "export.txt")
        assert set(_names(fields)) == {"aadhaar", "pan"}

    def test_txt_json_array_content(self):
        data = json.dumps([
            {"aadhaar": "2345 6789 0123"},
            {"aadhaar": "3456 7890 1234"},
        ]).encode()
        fields = extract_columns(data, "export.txt")
        assert _names(fields) == ["aadhaar"]

    def test_txt_csv_content(self):
        data = b"aadhaar,pan\n2345 6789 0123,ABCDE1234F\n3456 7890 1234,BCDFE2345G\n"
        fields = extract_columns(data, "export.txt")
        assert set(_names(fields)) == {"aadhaar", "pan"}

    def test_log_file_falls_back_to_raw_lines(self):
        data = b"[INFO] server started\n[ERROR] disk full\n[INFO] retry...\n"
        fields = extract_columns(data, "app.log")
        # Unstructured — fallback returns one Field with raw lines
        assert len(fields) == 1
        assert fields[0].name == "app.log"
        assert len(fields[0].sample_values) == 3


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_bytes_returns_empty_list(self):
        assert extract_columns(b"", "data.csv") == []

    def test_whitespace_only_returns_empty_list(self):
        assert extract_columns(b"   \n  \n  ", "data.csv") == []

    def test_single_line_csv_header_only(self):
        # Header with no data rows — no fields with values
        data = b"id,name,email\n"
        fields = extract_columns(data, "empty.csv")
        # All columns have no data values
        for f in fields:
            assert f.sample_values == []

    def test_single_line_json_object(self):
        data = json.dumps({"pan": "ABCDE1234F"}).encode()
        fields = extract_columns(data, "record.json")
        assert _values(fields, "pan") == ["ABCDE1234F"]

    def test_utf8_bom_stripped(self):
        bom = b"\xef\xbb\xbf"
        data = bom + b"name,pan\nAmit Kumar,ABCDE1234F\n"
        fields = extract_columns(data, "data.csv")
        # BOM must not corrupt the first column name
        assert fields[0].name == "name"

    def test_large_content_truncated_to_sample_size(self):
        rows = "\n".join(f"row_{i},ABCDE{i:04d}F" for i in range(200))
        data = ("aadhaar,pan\n" + rows).encode()
        fields = extract_columns(data, "big.csv", sample_size=50)
        assert len(_values(fields, "pan")) == 50

    def test_max_columns_cap(self):
        from app.scanners.structured_sampler import _MAX_COLUMNS
        # 60 columns, each with one value
        header = ",".join(f"col_{i}" for i in range(60))
        row = ",".join(str(i) for i in range(60))
        data = (header + "\n" + row + "\n").encode()
        fields = extract_columns(data, "wide.csv")
        assert len(fields) <= _MAX_COLUMNS

    def test_empty_column_values_skipped(self):
        data = b"aadhaar,notes\n2345 6789 0123,\n3456 7890 1234,\n"
        fields = extract_columns(data, "sparse.csv")
        # "notes" column has only empty values — should not appear
        assert "notes" not in _names(fields)

    def test_unsupported_format_returns_raw_fallback(self):
        # Parquet magic bytes — binary, not parseable as text structure
        data = b"PAR1\x00\x00some binary content here\x00"
        fields = extract_columns(data, "data.parquet")
        # Falls back to raw lines under the file key
        assert len(fields) == 1
        assert fields[0].name == "data.parquet"
