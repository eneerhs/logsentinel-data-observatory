"""Vectorized Common Log Format cleaning; no visitor profiling."""

import re

import pandas as pd


LOG_PATTERN = (r'^(?P<visitor>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
               r'"(?P<request>.*)"\s+(?P<status_raw>\S+)\s+(?P<bytes_raw>\S+)\s*$')
REQUEST_PATTERN = r'^(?P<method>[A-Za-z]+)\s+(?P<target>\S+)(?:\s+HTTP/(?P<version>\d\.\d))?$'

# These are measured operations, not a claim that every source needs every repair.
STEPS = [
    ("Blank lines", "Remove empty physical records", "str.strip, eq", "A blank line is not a request."),
    ("Encoding damage", "Quarantine records with replacement characters", "str.contains", "Do not guess what a damaged request meant."),
    ("Unstructured records", "Extract named columns; quarantine malformed lines", "str.extract", "Whitespace varies; quoted requests may contain spaces."),
    ("Timestamp validation", "Parse explicit day/month/time and offset; quarantine invalid times", "to_datetime(errors='coerce')", "Invalid times must not silently become today's date."),
    ("Timezone normalization", "Convert valid timestamps to UTC", "to_datetime(utc=True)", "Local midnight is 04:00 UTC here; UTC dates may extend into September."),
    ("Broken request lines", "Parse method, target, optional HTTP version; quarantine invalid requests", "str.extract", "Keep legacy requests without a version; do not invent HTTP/1.0."),
    ("Method case", "Normalize request method to uppercase", "str.upper", "Path case is preserved because URLs can be case-sensitive."),
    ("Legacy protocol", "Keep absent HTTP version as null", "isna, string dtype", "Missing protocol is unknown, not a fabricated version."),
    ("Status validation", "Coerce numeric codes; quarantine non-integers and codes outside 100–599", "to_numeric, between, mod", "404 and 500 are valid observations, not dirty rows to delete."),
    ("Unknown byte counts", "Map '-' to nullable integer, retaining known zero", "replace, to_numeric, Int64", "Unknown bytes are not zero; byte totals are known-byte totals only."),
    ("Invalid byte counts", "Turn negative, fractional, overflow and nonnumeric sizes into null", "between, mod, mask", "Keep the request when its byte count is unusable."),
    ("Query strings", "Remove query strings for route aggregation", "str.split", "Queries fragment the same route and may expose sensitive values."),
    ("Invalid targets", "Require a slash-prefixed path; quarantine other targets", "str.startswith", "Do not lowercase, URL-decode, or merge distinct paths."),
    ("Visitor identifiers", "Discard client hostnames/IP addresses", "column selection", "Archive terms request general traffic analysis, not profiling."),
    ("Duplicate-looking requests", "Measure exact repeats; retain them", "duplicated", "Second-resolution logs cannot prove repeats are duplicate ingestion."),
    ("Resource grouping", "Derive extension groups and error indicators", "str.extract, map, between", "Missing extension means page/route; it does not imply HTML content."),
]


def clean_chunk(raw, first_line=1):
    """Return cleaned rows, exclusive reject reasons, and overlapping step counts."""
    raw = raw.astype("string").reset_index(drop=True)
    text = raw.str.strip()
    frame = text.str.extract(LOG_PATTERN)
    blank = text.eq("")
    damaged = text.str.contains("\ufffd", regex=False)
    parsed = frame["time"].notna()
    timestamp = pd.to_datetime(frame["time"], format="%d/%b/%Y:%H:%M:%S %z", errors="coerce", utc=True)
    request = frame["request"].str.extract(REQUEST_PATTERN)
    method = request["method"].str.upper()
    status = pd.to_numeric(frame["status_raw"], errors="coerce")
    valid_status = status.between(100, 599) & status.mod(1).eq(0)
    byte_token = frame["bytes_raw"].replace("-", pd.NA)
    byte_number = pd.to_numeric(byte_token, errors="coerce")
    # Use a strict safe ceiling before integer conversion; never round an overflow.
    valid_bytes = byte_number.between(0, 2**53 - 1) & byte_number.mod(1).eq(0)
    size = byte_number.where(valid_bytes).astype("Int64")
    path = request["target"].str.split("?", n=1).str[0]
    valid_path = path.str.startswith("/").fillna(False) & path.str.contains(r"[\x00-\x20\x7f]", regex=True).fillna(True).eq(False)

    reasons = pd.Series(pd.NA, index=raw.index, dtype="string")
    # A small fixed rule loop assigns one reason per rejected row; cleaning is vectorized.
    for mask, reason in [(blank, "blank"), (damaged, "encoding"), (~parsed, "format"),
                         (timestamp.isna(), "timestamp"), (method.isna(), "request"),
                         (~valid_status.fillna(False), "status"), (~valid_path, "target")]:
        reasons = reasons.mask(reasons.isna() & mask, reason)
    keep = reasons.isna()
    extension = path.str.extract(r"\.([A-Za-z0-9]+)$", expand=False).str.lower()
    resource = extension.map({"gif": "image", "jpg": "image", "jpeg": "image", "png": "image",
                              "xbm": "image", "html": "document", "htm": "document",
                              "txt": "text", "pdf": "document", "ps": "document"})
    resource = resource.fillna("other").mask(extension.isna(), "page/route")
    cleaned = pd.DataFrame({
        "source_line": pd.Series(range(first_line, first_line + len(raw)), dtype="int64"),
        "timestamp_utc": timestamp, "day_utc": timestamp.dt.strftime("%Y-%m-%d"),
        "hour_utc": timestamp.dt.strftime("%Y-%m-%d %H:00"), "method": method,
        "path": path, "http_version": request["version"].astype("string"),
        "status": status.where(keep, 100).fillna(100).astype("int16"), "bytes": size,
        "resource_type": resource, "is_client_error": status.between(400, 499).fillna(False).astype("int8"),
        "is_server_error": status.between(500, 599).fillna(False).astype("int8"),
    }).loc[keep].copy()
    measured = [blank, damaged, ~parsed & ~blank, parsed & timestamp.isna(),
                parsed & timestamp.notna(), parsed & method.isna(),
                keep & request["method"].ne(method), keep & request["version"].isna(),
                parsed & ~valid_status.fillna(False), keep & frame["bytes_raw"].eq("-"),
                keep & frame["bytes_raw"].ne("-") & ~valid_bytes.fillna(False),
                keep & request["target"].str.contains("?", regex=False).fillna(False),
                parsed & method.notna() & ~valid_path, keep,
                text.duplicated(keep="first") & keep, keep]
    counts = [int(mask.fillna(False).sum()) for mask in measured]
    # Only privacy-redacted examples are saved; no raw visitor or query values leave this function.
    safe = text.str.replace(r"^\S+", "[visitor]", regex=True).str.replace(r'\?[^\s"]*', '?[redacted]', regex=True)
    examples = [safe.loc[m.fillna(False)].iloc[0][:260] if m.fillna(False).any() else "No occurrence in this input"
                for m in measured]
    return cleaned, reasons.value_counts().to_dict(), counts, examples, safe.iloc[:3].tolist()
