# Cleaning report

Measured from the unchanged NASA August 1995 file on 14 December 2026. See DATA_SOURCE.md for the source, checksum and privacy restrictions.

Physical lines: **1,569,898**. Accepted: **1,568,754**. Quarantined: **1,144**.

Exclusive rejection reasons: {'request': 1076, 'target': 58, 'encoding': 10}. Reason priority is blank, encoding, format, timestamp, request, status, target. A record appears in at most one rejected category.

The following 16 operations include repairs, validation, transformations and explicit retention decisions. Counts overlap and are not additive. Zero is an honest zero, not a claimed repair. The code applies each operation using vectorized pandas calls.

## 1. Blank lines

**Problem/consequence:** A blank line is not a request.

**Decision/fix:** Remove empty physical records.

**Functions:** `str.strip, eq`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 2. Encoding damage

**Problem/consequence:** Do not guess what a damaged request meant.

**Decision/fix:** Quarantine records with replacement characters.

**Functions:** `str.contains`. **Measured affected/considered records:** 10.

**Privacy-redacted observed example:** `[visitor] - - [14/Aug/1995:15:51:37 -0400] "��6��T7�F��F" 400 -`

## 3. Unstructured records

**Problem/consequence:** Whitespace varies; quoted requests may contain spaces.

**Decision/fix:** Extract named columns; quarantine malformed lines.

**Functions:** `str.extract`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 4. Timestamp validation

**Problem/consequence:** Invalid times must not silently become today's date.

**Decision/fix:** Parse explicit day/month/time and offset; quarantine invalid times.

**Functions:** `to_datetime(errors='coerce')`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 5. Timezone normalization

**Problem/consequence:** Local midnight is 04:00 UTC here; UTC dates may extend into September.

**Decision/fix:** Convert valid timestamps to UTC.

**Functions:** `to_datetime(utc=True)`. **Measured affected/considered records:** 1,569,898.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:00:01 -0400] "GET /shuttle/missions/sts-68/news/sts-68-mcc-05.txt HTTP/1.0" 200 1839`

## 6. Broken request lines

**Problem/consequence:** Keep legacy requests without a version; do not invent HTTP/1.0.

**Decision/fix:** Parse method, target, optional HTTP version; quarantine invalid requests.

**Functions:** `str.extract`. **Measured affected/considered records:** 1,085.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:02:43:28 -0400] "GET / HTTP/V1.0" 200 7280`

## 7. Method case

**Problem/consequence:** Path case is preserved because URLs can be case-sensitive.

**Decision/fix:** Normalize request method to uppercase.

**Functions:** `str.upper`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 8. Legacy protocol

**Problem/consequence:** Missing protocol is unknown, not a fabricated version.

**Decision/fix:** Keep absent HTTP version as null.

**Functions:** `isna, string dtype`. **Measured affected/considered records:** 1,790.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:12:37 -0400] "GET /history/apollo/apollo-13/apollo-13-patch-small.gif" 200 12859`

## 9. Status validation

**Problem/consequence:** 404 and 500 are valid observations, not dirty rows to delete.

**Decision/fix:** Coerce numeric codes; quarantine non-integers and codes outside 100–599.

**Functions:** `to_numeric, between, mod`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 10. Unknown byte counts

**Problem/consequence:** Unknown bytes are not zero; byte totals are known-byte totals only.

**Decision/fix:** Map '-' to nullable integer, retaining known zero.

**Functions:** `replace, to_numeric, Int64`. **Measured affected/considered records:** 14,003.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:03:53 -0400] "GET /shuttle/missions/sts-73/news HTTP/1.0" 302 -`

## 11. Invalid byte counts

**Problem/consequence:** Keep the request when its byte count is unusable.

**Decision/fix:** Turn negative, fractional, overflow and nonnumeric sizes into null.

**Functions:** `between, mod, mask`. **Measured affected/considered records:** 0.

**Privacy-redacted observed example:** `No occurrence in this input`

## 12. Query strings

**Problem/consequence:** Queries fragment the same route and may expose sensitive values.

**Decision/fix:** Remove query strings for route aggregation.

**Functions:** `str.split`. **Measured affected/considered records:** 27,909.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:00:57 -0400] "GET /cgi-bin/imagemap/countdown70?[redacted] HTTP/1.0" 302 85`

## 13. Invalid targets

**Problem/consequence:** Do not lowercase, URL-decode, or merge distinct paths.

**Decision/fix:** Require a slash-prefixed path; quarantine other targets.

**Functions:** `str.startswith`. **Measured affected/considered records:** 58.

**Privacy-redacted observed example:** `[visitor] - - [04/Aug/1995:03:09:58 -0400] "GET :// HTTP/1.0" 404 -`

## 14. Visitor identifiers

**Problem/consequence:** Archive terms request general traffic analysis, not profiling.

**Decision/fix:** Discard client hostnames/IP addresses.

**Functions:** `column selection`. **Measured affected/considered records:** 1,568,754.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:00:01 -0400] "GET /shuttle/missions/sts-68/news/sts-68-mcc-05.txt HTTP/1.0" 200 1839`

## 15. Duplicate-looking requests

**Problem/consequence:** Second-resolution logs cannot prove repeats are duplicate ingestion.

**Decision/fix:** Measure exact repeats; retain them.

**Functions:** `duplicated`. **Measured affected/considered records:** 531.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:01:21:52 -0400] "GET /history/apollo/apollo.html HTTP/1.0" 200 3260`

## 16. Resource grouping

**Problem/consequence:** Missing extension means page/route; it does not imply HTML content.

**Decision/fix:** Derive extension groups and error indicators.

**Functions:** `str.extract, map, between`. **Measured affected/considered records:** 1,568,754.

**Privacy-redacted observed example:** `[visitor] - - [01/Aug/1995:00:00:01 -0400] "GET /shuttle/missions/sts-68/news/sts-68-mcc-05.txt HTTP/1.0" 200 1839`

## Important before/after meanings

- Byte token `-` becomes nullable `pd.NA`; recorded `0` stays integer zero. There are 14,003 unknown accepted sizes, so total known bytes describes incomplete size coverage.
- Local `01/Aug/1995:23:30:00 -0400` becomes `1995-08-02 03:30:00+00:00` (a synthetic boundary illustration, also tested). UTC grouping deliberately changes the calendar date.
- `/route?value=...` becomes `/route`, but `/Route` and `/route` remain distinct. Percent escapes are not decoded.
- Versionless `GET /route` keeps an unknown version rather than invented HTTP/1.0.
- 404, 500 and 304 remain valid recorded outcomes. They drive the analysis rather than being removed as “errors”.
- Exact repeat measurement is within each 8 MiB input chunk, not global. All repeat-looking requests stay because one-second timestamps cannot prove duplicate ingestion.
- Encoding-damaged rows are quarantined rather than guessed. Rejected full records are not persisted; counts and source line numbers permit local investigation.

## Storage and verification

Cleaned, typed columns stream into Snappy Parquet row groups and SQLite requests. The same database retains P3 monitors/checks/incidents. The independent parquet_slice.py reads selected dates and only day_utc/status/bytes with pyarrow predicate filters and column projection. A new output directory prevents replacing earlier runs; failed/interrupted new runs are removed.

The pipeline page displays every measured operation, privacy-redacted raw excerpts, cleaned SQLite rows, tables, and the actual cleaning function. Automated tests use synthetic adversarial rows to exercise safeguards with zero observed occurrences in the real file. No synthetic defects are represented as actual NASA defects.

## Story and chart choices

The top recorded missing route `/pub/winvn/readme.txt` has 1,337 404 responses. A horizontal bar chart prioritizes routes for review and accommodates long names. Daily traffic lines show volume over time with gaps for unobserved dates. Daily 4xx/5xx share lines use per-day request denominators, so busy days do not automatically appear worse. HTTP status bars retain caching responses such as 304. No scatter/hexbin is used because there is no meaningful pair of continuous per-request measurements such as latency versus size.

Daily error rates are response shares among accepted recorded requests, not service uptime. UTC edge dates are partial. Missing byte counts exclude those rows only from byte totals, not request/error denominators. The highest observed daily 4xx share is 1.2690% on 1995-08-27 UTC (404/403 requests divided by all 31,835 accepted requests that day).
