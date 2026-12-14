"""Download, clean in bounded chunks, save Parquet, and publish a new SQLite run."""

import gzip
import hashlib
import json
import shutil
import sqlite3
import ssl
import urllib.request
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from cleaning import STEPS, clean_chunk
from database import initialize

SOURCE_URL = "https://raw.githubusercontent.com/greymd/NASA-HTTP/main/NASA_access_log_Aug95.gz"
SOURCE_SHA256 = "14995aed0ba4558ab832613ebea9a3ef2d87cb4297fc67f5694e0032bbb6b788"
SOURCE_PAGE = "https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html"
MAX_SOURCE = 300 * 1024 * 1024


def download(destination):
    path = Path(destination)
    if path.exists() or not path.parent.is_dir():
        raise ValueError("Choose a new download filename inside an existing directory")
    created = False
    try:
        with path.open("xb") as output:
            created = True
            with urllib.request.urlopen(SOURCE_URL, timeout=30, context=ssl.create_default_context()) as response:
                total = 0
                while block := response.read(1024 * 1024):
                    total += len(block)
                    if total > 30 * 1024 * 1024:
                        raise ValueError("Download exceeds the 30 MiB safety limit")
                    output.write(block)
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if digest != SOURCE_SHA256:
            raise ValueError("Source checksum changed; download rejected. Review the source first")
    except BaseException:
        if created:
            path.unlink(missing_ok=True)
        raise
    return path


def read_chunks(handle):
    """Bound input I/O; the per-record transformations belong to pandas, not this loop."""
    lines, batch_bytes, total_bytes = [], 0, 0
    while line := handle.readline(65537):
        total_bytes += len(line)
        if len(line) > 65536 or total_bytes > MAX_SOURCE:
            raise ValueError("Expanded input exceeds 300 MiB or contains a line over 64 KiB")
        lines.append(line)
        batch_bytes += len(line)
        if batch_bytes >= 8 * 1024 * 1024:
            yield lines
            lines, batch_bytes = [], 0
    if lines:
        yield lines


def run_pipeline(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in (".gz", ".log", ".txt"):
        raise ValueError("Input must be an existing .gz, .log, or .txt file")
    if source.stat().st_size > MAX_SOURCE or not output.parent.is_dir():
        raise ValueError("Input is too large, or the output parent directory is missing")
    output.mkdir()  # Never replace an earlier run, database, or unrelated directory.
    writer = None
    connection = None
    try:
        with source.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        initialize(output / "desk.db")
        connection = sqlite3.connect(output / "desk.db")
        connection.execute("CREATE TABLE minute_batches (minute_utc TEXT NOT NULL, requests INTEGER NOT NULL, server_errors INTEGER NOT NULL)")
        connection.execute("""CREATE TABLE requests (
          source_line INTEGER PRIMARY KEY, timestamp_utc TEXT NOT NULL, day_utc TEXT NOT NULL,
          hour_utc TEXT NOT NULL, method TEXT NOT NULL, path TEXT NOT NULL,
          http_version TEXT, status INTEGER NOT NULL CHECK(status BETWEEN 100 AND 599),
          bytes INTEGER CHECK(bytes >= 0), resource_type TEXT NOT NULL,
          is_client_error INTEGER NOT NULL, is_server_error INTEGER NOT NULL)""")
        counts = [0] * len(STEPS)
        examples = ["No occurrence in this input"] * len(STEPS)
        rejects = {}
        raw_sample = []
        total = accepted = 0
        opener = gzip.open if source.suffix.lower() == ".gz" else open
        with opener(source, "rt", encoding="utf-8", errors="replace") as handle:
            for lines in read_chunks(handle):
                clean, rejected, measured, samples, preview = clean_chunk(pd.Series(lines, dtype="string"), total + 1)
                total += len(lines)
                accepted += len(clean)
                for i, count in enumerate(measured):
                    counts[i] += count
                    if examples[i] == "No occurrence in this input" and count:
                        examples[i] = samples[i]
                for key, count in rejected.items():
                    rejects[key] = rejects.get(key, 0) + int(count)
                if not raw_sample:
                    raw_sample = preview
                if clean.empty:
                    continue
                table = pa.Table.from_pandas(clean, preserve_index=False)
                if writer is None:
                    writer = pq.ParquetWriter(output / "cleaned.parquet", table.schema, compression="snappy")
                writer.write_table(table)
                # Project 1's server-wide 5xx-per-minute rule, ported to pandas aggregation.
                minute = clean.assign(minute_utc=clean["timestamp_utc"].dt.strftime("%Y-%m-%dT%H:%M:00Z"))
                minute = minute.groupby("minute_utc", as_index=False).agg(requests=("status", "size"), server_errors=("is_server_error", "sum"))
                minute.to_sql("minute_batches", connection, if_exists="append", index=False)
                sql_rows = clean.copy()
                sql_rows["timestamp_utc"] = sql_rows["timestamp_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                sql_rows.to_sql("requests", connection, if_exists="append", index=False, chunksize=5000)
        if not accepted:
            raise ValueError("No usable requests. Check the Common Log Format input")
        writer.close()
        writer = None
        connection.executescript("CREATE INDEX requests_day ON requests(day_utc); CREATE INDEX requests_path ON requests(path);")
        connection.executescript("""CREATE TABLE error_minutes AS
            SELECT minute_utc, SUM(requests) requests, SUM(server_errors) server_errors
            FROM minute_batches GROUP BY minute_utc HAVING SUM(server_errors) >= 5;
            DROP TABLE minute_batches;""")
        report = {"source": SOURCE_PAGE if digest == SOURCE_SHA256 else "User-provided Common Log Format input",
                  "download_url": SOURCE_URL if digest == SOURCE_SHA256 else None,
                  "sha256": digest, "source_lines": total, "accepted": accepted,
                  "rejected": total - accepted, "reject_reasons": rejects,
                  "raw_sample_redacted": raw_sample,
                  "steps": [{"name": s[0], "action": s[1], "functions": s[2], "nuance": s[3],
                             "affected": counts[i], "example_redacted": examples[i]} for i, s in enumerate(STEPS)],
                  "duplicate_scope": "Exact repeated physical lines measured within each 8 MiB chunk; retained. Not a global deduplication count."}
        connection.execute("CREATE TABLE pipeline_report (id INTEGER PRIMARY KEY CHECK(id=1), report TEXT NOT NULL)")
        connection.execute("INSERT INTO pipeline_report VALUES (1, ?)", (json.dumps(report),))
        connection.commit()
        (output / "cleaning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    except BaseException:
        if writer is not None:
            writer.close()
        if connection is not None:
            connection.close()
            connection = None
        # output was created exclusively by this call, never an existing user directory.
        shutil.rmtree(output)
        raise
    finally:
        if connection is not None:
            connection.close()


def open_database(path):
    path = Path(path).resolve()
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("SELECT report FROM pipeline_report WHERE id=1").fetchone()[0]
    except BaseException:
        connection.close()
        raise
    return connection


def summary(connection, start, end):
    if start > end:
        raise ValueError("Start date must be on or before end date")
    # Aggregate in SQL/pandas; do not bring millions of rows into the browser.
    daily = pd.read_sql_query("""SELECT day_utc, COUNT(*) requests,
        SUM(is_client_error) client_errors, SUM(is_server_error) server_errors,
        COUNT(bytes) known_sizes, SUM(bytes) known_bytes FROM requests
        WHERE day_utc BETWEEN ? AND ? GROUP BY day_utc ORDER BY day_utc""", connection, params=(start, end))
    paths = pd.read_sql_query("""SELECT path, COUNT(*) requests FROM requests
        WHERE day_utc BETWEEN ? AND ? AND status=404 GROUP BY path ORDER BY requests DESC, path LIMIT 10""",
        connection, params=(start, end))
    codes = pd.read_sql_query("""SELECT status, COUNT(*) requests FROM requests
        WHERE day_utc BETWEEN ? AND ? GROUP BY status ORDER BY status""", connection, params=(start, end))
    daily["client_rate"] = daily["client_errors"].div(daily["requests"]).mul(100)
    daily["server_rate"] = daily["server_errors"].div(daily["requests"]).mul(100)
    return daily, paths, codes
