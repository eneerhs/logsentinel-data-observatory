import gzip
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app import create_app
from cleaning import clean_chunk
from parquet_slice import select_requests
from pipeline import download, open_database, run_pipeline, summary


def line(request="GET /a?token=private HTTP/1.0", status="200", size="10", time="01/Aug/1995:23:30:00 -0400"):
    return f'visitor.example - - [{time}] "{request}" {status} {size}\n'


class CleaningTests(unittest.TestCase):
    def clean(self, *rows):
        return clean_chunk(pd.Series(rows, dtype="string"))

    def test_unknown_zero_and_invalid_bytes_are_distinct(self):
        clean, _, counts, _, _ = self.clean(line(size="-"), line(size="0"), line(size="-3"), line(size="1.5"), line(size="huge"), line(size="9999999999999999999999999999"))
        self.assertEqual(len(clean), 6)
        self.assertEqual(clean.bytes.isna().sum(), 5)
        self.assertEqual(clean.bytes.iloc[1], 0)
        self.assertEqual(counts[9:11], [1, 4])

    def test_utc_day_changes_and_query_privacy(self):
        clean, _, _, _, raw = self.clean(line())
        self.assertEqual(clean.day_utc.iloc[0], "1995-08-02")
        self.assertEqual(clean.path.iloc[0], "/a")
        self.assertNotIn("visitor.example", raw[0])
        self.assertNotIn("private", raw[0])
        self.assertNotIn("visitor", clean.columns)

    def test_legacy_requests_duplicates_path_case_and_http_failures_retained(self):
        clean, _, counts, _, _ = self.clean(line("get /Case", "404", "-"), line("get /Case", "404", "-"), line(status="500"))
        self.assertEqual(len(clean), 3)
        self.assertEqual(clean.method.iloc[0], "GET")
        self.assertEqual(clean.path.iloc[0], "/Case")
        self.assertTrue(pd.isna(clean.http_version.iloc[0]))
        self.assertEqual(counts[14], 1)
        self.assertEqual(clean.is_server_error.sum(), 1)

    def test_reject_reasons_are_exclusive(self):
        clean, reasons, _, _, _ = self.clean("\n", "nonsense\n", line(time="not a date"), line(status="999"), line(request="GET http://bad.example/ HTTP/1.0"), line(request="BROKEN"), line(request="GET /\ufffd HTTP/1.0"))
        self.assertTrue(clean.empty)
        self.assertEqual(sum(reasons.values()), 7)
        self.assertEqual(set(reasons), {"blank", "format", "timestamp", "status", "target", "request", "encoding"})

    def test_fractional_nonnumeric_and_negative_status_rejected(self):
        clean, reasons, *_ = self.clean(line(status="200.5"), line(status="oops"), line(status="-1"))
        self.assertTrue(clean.empty)
        self.assertEqual(reasons["status"], 3)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.source = self.folder / "sample.log"
        self.source.write_text(line() + line(size="-") + "bad record\n" + line(status="404"), encoding="utf-8")
        self.run = self.folder / "run"

    def test_full_pipeline_parquet_sql_report_and_filter(self):
        report = run_pipeline(self.source, self.run)
        self.assertEqual((report["source_lines"], report["accepted"], report["rejected"]), (4, 3, 1))
        with closing(open_database(self.run / "desk.db")) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 3)
            daily, _, _ = summary(connection, "1995-08-01", "1995-08-03")
            self.assertEqual(daily.requests.sum(), 3)
            self.assertEqual(daily.known_sizes.sum(), 2)
        selected = select_requests(self.run / "cleaned.parquet", "1995-08-02", "1995-08-02")
        self.assertEqual(list(selected.columns), ["day_utc", "status", "bytes"])
        self.assertEqual(len(selected), 3)
        self.assertTrue(select_requests(self.run / "cleaned.parquet", "1996-01-01", "1996-01-02").empty)

    def test_output_preservation_and_cleanup_on_failure(self):
        self.run.mkdir()
        important = self.run / "important.txt"
        important.write_text("keep")
        with self.assertRaises(FileExistsError):
            run_pipeline(self.source, self.run)
        self.assertEqual(important.read_text(), "keep")
        bad = self.folder / "bad.log"
        bad.write_text("bad input")
        with self.assertRaisesRegex(ValueError, "No usable"):
            run_pipeline(bad, self.folder / "failed")
        self.assertFalse((self.folder / "failed").exists())

    def test_gzip_and_long_line_guard(self):
        zipped = self.folder / "sample.gz"
        with gzip.open(zipped, "wt") as handle:
            handle.write(line())
        self.assertEqual(run_pipeline(zipped, self.run)["accepted"], 1)
        self.source.write_text("x" * 70000)
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            run_pipeline(self.source, self.folder / "long")
        self.assertFalse((self.folder / "long").exists())

    def test_project_one_error_spike_rule_uses_pandas(self):
        self.source.write_text(line(status="500") * 5)
        run_pipeline(self.source, self.run)
        with closing(sqlite3.connect(self.run / "desk.db")) as connection:
            self.assertEqual(connection.execute("SELECT server_errors FROM error_minutes").fetchone()[0], 5)

    def test_download_refuses_existing_file_before_network(self):
        with patch("urllib.request.urlopen") as network:
            with self.assertRaises(ValueError):
                download(self.source)
            network.assert_not_called()

    def test_failed_download_removes_only_new_file(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                download(self.folder / "new.gz")
        self.assertFalse((self.folder / "new.gz").exists())

    def test_dashboard_dates_empty_pipeline_and_csrf(self):
        run_pipeline(self.source, self.run)
        client = create_app(self.run).test_client()
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/pipeline").status_code, 200)
        self.assertEqual(client.get("/incidents").status_code, 200)
        self.assertEqual(client.get("/?start=wrong").status_code, 400)
        self.assertEqual(client.get("/?start=1996-01-02&end=1995-01-01").status_code, 400)
        self.assertIn(b"No recorded requests", client.get("/?start=1996-01-01&end=1996-01-02").data)
        self.assertEqual(client.post("/monitors", data={"name": "bad"}).status_code, 400)
        with client.session_transaction() as session:
            token = session["csrf"]
        client.post("/monitors", data={"csrf": token, "name": "<script>alert(1)</script>", "url": "https://example.com/", "failures": "2"})
        self.assertNotIn(b"<script>alert(1)</script>", client.get("/incidents").data)

    def test_database_reader_does_not_create_missing_file(self):
        with self.assertRaises(sqlite3.OperationalError):
            open_database(self.folder / "missing.db")
        self.assertFalse((self.folder / "missing.db").exists())

    def test_corrupt_gzip_and_interrupt_leave_no_partial_run(self):
        bad = self.folder / "broken.gz"
        bad.write_bytes(b"not gzip")
        with self.assertRaises(OSError):
            run_pipeline(bad, self.run)
        self.assertFalse(self.run.exists())
        with patch("pipeline.clean_chunk", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_pipeline(self.source, self.run)
        self.assertFalse(self.run.exists())

    def test_cli_pipeline_and_bad_arguments_are_clean(self):
        script = Path(__file__).resolve().parents[1] / "cli.py"
        windows_environment = dict(__import__("os").environ, PYTHONIOENCODING="cp1252")
        help_result = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, env=windows_environment, timeout=30)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        completed = subprocess.run([sys.executable, script, "pipeline", "--input", str(self.source), "--output", str(self.run)], capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        for arguments in [("pipeline", "--input", str(self.folder / "missing.log"), "--output", str(self.folder / "new")),
                          ("serve", "--run", str(self.run), "--port", "-1"),
                          ("serve", "--run", str(self.folder / "missing"))]:
            result = subprocess.run([sys.executable, script, *arguments], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)

    def test_filtered_parquet_rejects_bad_or_reversed_dates(self):
        run_pipeline(self.source, self.run)
        for start, end in [("wrong", "1995-08-02"), ("1995-08-03", "1995-08-01")]:
            with self.assertRaises(ValueError):
                select_requests(self.run / "cleaned.parquet", start, end)


if __name__ == "__main__":
    unittest.main()
