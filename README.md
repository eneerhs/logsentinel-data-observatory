# LogSentinel Data Observatory

COE203 Advanced Programming with Python · Istinye University · Project 4 · Group Programmers.

A local web application turns unstructured web-server logs into a documented, reproducible traffic analysis. An operations team can distinguish frequently missing routes from service failures, inspect every cleaning decision, and use the earlier live incident workflow alongside the historical analysis.

## How it combines Projects 1–3

- **Project 1:** the server-wide rule “at least five 5xx responses in a minute” is ported from `ErrorSpikeDetector` to pandas `groupby().agg()` in `pipeline.py`. It operates on UTC calendar minutes. It creates historical review signals, not live incidents. Visitor-focused security rules are deliberately excluded from this archive analysis.
- **Project 2:** `monitor.py` retains real HTTP fetching, HTML parsing, hashing, and event classification. `demo_server.py` retains the repeatable offline HTTP sequence.
- **Project 3:** `database.py`, `incident_cli.py` (formerly `cli.py`), and `notifications.py` retain monitors/checks/incidents, acknowledgement/recovery, parameterized SQL, transactions, and optional TLS SMTP email. The web incident desk calls these same functions, using the same SQLite database as the analytics tables.
- **Project 4:** vectorized pandas cleaning, a measured cleaning ledger, Parquet, SQLite request storage, date-filtered Plotly charts, and graphical monitor/check/acknowledge controls.

## Install and run

Use **Python 3.12** (the tested version), about 1 GB of free disk space and preferably 4 GB of RAM. Dependencies are pinned to the versions used for verification. This is a local classroom application, not a publicly hosted service.

```console
python -m venv .venv
```

Windows PowerShell activation:

```powershell
.venv\Scripts\Activate.ps1
```

macOS/Linux activation:

```console
source .venv/bin/activate
```

If activation is blocked, invoke `.venv\Scripts\python.exe` directly instead of changing system policies.

```console
python -m pip install -r requirements.txt
python cli.py --help
```

### Full real-data pipeline

Create `data` and `runs` folders (File Explorer or `mkdir data` and `mkdir runs`). Then:

```console
python cli.py download --output data/NASA_access_log_Aug95.gz
python cli.py pipeline --input data/NASA_access_log_Aug95.gz --output runs/nasa-aug95
python cli.py serve --run runs/nasa-aug95 --port 8080
```

Open **http://127.0.0.1:8080**. The download needs internet once. Cleaning and the dashboard work offline afterward. Plotly JavaScript comes from the installed package, not a CDN. The full run can take a few minutes depending on the machine and produces roughly 300 MB of SQLite/Parquet artifacts.

The downloader verifies a fixed SHA-256 from the inspected mirror. Changed content is rejected for review. For a repeat, choose a new output filename/run directory. Existing files and run directories are never overwritten. Parent directories must already exist. Input must be Common Log Format `.gz`, `.log`, or `.txt`, at most 300 MiB expanded with a 64 KiB line limit. This is a bounded course pipeline, not an arbitrary-format parser.

### Small offline smoke demo

`sample_access.log` is an explicitly synthetic fixture, not the real dataset and not the basis of the reported NASA findings.

```console
python cli.py pipeline --input sample_access.log --output runs/smoke
python cli.py serve --run runs/smoke --port 8081
```

### Separate Parquet reader (bonus)

```console
python parquet_slice.py --input runs/nasa-aug95/cleaned.parquet --start 1995-08-20 --end 1995-08-27
```

This independent script uses `pd.read_parquet(engine='pyarrow', columns=[...], filters=[...])` to return only three columns and matching UTC dates. The engine can prune row groups where metadata allows; it does not guarantee every compressed block is skipped for a filter. Data is not first loaded in full and then filtered in Python.

## Dashboard pages

- **Traffic dashboard `/`:** inclusive UTC date filters, daily request line, daily 4xx/5xx rate lines, horizontal top-ten 404 routes, response-code bars, and historical error-minute signals. Apply dates to recalculate every displayed metric. Empty ranges have a meaningful empty state. Missing days remain gaps, not measured zero traffic. First and last UTC dates can be partial days.
- **Cleaning pipeline `/pipeline`:** redacted source excerpts, all 16 measured operations, row counts, decisions, exclusive rejection reasons, actual cleaning source, a cleaned SQLite sample and database tables.
- **Incident desk `/incidents`:** add a monitor, run a real HTTP check, optionally email a transition, acknowledge an incident with a note, and view recovery history. It does not automatically convert historical NASA errors into present-day incidents.

### Live incident demo

In a separate terminal, start a NEW demo server:

```console
python demo_server.py
```

On the Incident desk page, add “Customer portal”, URL `http://127.0.0.1:8765/`, threshold 1. Click **Run one check** three times: baseline, content change, failure/opened. Add an investigation note and acknowledge. Click once more: recovered/resolved. Do not visit the demo URL beforehand: each GET advances its sequence. The standard threshold is 2. Acknowledgement records investigation; a healthy response resolves even an unacknowledged incident.

The original argument CLI also works against the same run database:

```console
python cli.py incident --help
python cli.py incident --db runs/nasa-aug95/desk.db monitor-list
python cli.py incident --db runs/nasa-aug95/desk.db incident-list
python cli.py incident --db runs/nasa-aug95/desk.db history --id 1
```

Use `monitor-add --name NAME --url URL --failures 1`, `monitor-update --id ID --name NAME --url URL --failures 2`, `monitor-delete --id ID`, `check --id ID [--timeout 5] [--email]`, `incident-ack --id ID --note TEXT`, or `incident-email --id ID` after `incident --db PATH`. History blocks monitor deletion and URL reassignment. Monitor names and threshold remain editable using the retained CLI. The GUI deliberately exposes only the actions needed for the demonstration.

### Optional email

Set these environment variables **locally**: `LOGSENTINEL_SMTP_HOST`, `LOGSENTINEL_SMTP_PORT` (default 465), `LOGSENTINEL_SMTP_USER`, `LOGSENTINEL_SMTP_PASSWORD`, `LOGSENTINEL_SMTP_FROM`, `LOGSENTINEL_SMTP_TO`. The provider must support implicit TLS/password or app-password authentication. `.env` files are ignored but not automatically loaded. No password belongs in this repo.

Checking the GUI email box or passing `--email` sends incident-opening/resolution mail through `SMTP_SSL` with certificate verification. Missing configuration prevents the check. A delivery failure after the database commit preserves the incident. Correct the settings and use `incident-email --id ID` to retry the incident's current state. SMTP acceptance does not prove inbox delivery; retry after uncertain delivery can duplicate a message. Automated tests mock SMTP. Live inbox delivery remains unverified and no claim of successful delivery is made.

## Cleaning and findings

Read [CLEANING_REPORT.md](CLEANING_REPORT.md) and [DATA_SOURCE.md](DATA_SOURCE.md). The measured full NASA run contains **1,569,898 physical lines**, **1,568,754 accepted requests**, and **1,144 rejected records**. Missing bytes among accepted rows: **14,003**, retained as null. These are measured results, not promises for arbitrary input. Sixteen documented operations include validation and retention decisions; they are not sixteen repaired defects.

The top missing route is `/pub/winvn/readme.txt` with 1,337 recorded 404 responses. This suggests reviewing a stale link. The peak observed daily 4xx share is about 1.27% on 27 August UTC. Neither metric identifies an attacker or measures complete service uptime. The archive documents a shutdown associated with Hurricane Erin during August 1–3. Source description prose contains inconsistent duration/total figures, so counts and coverage in this project come from the downloaded bytes and parsed timestamps.

## Database and run outputs

A successful NEW run contains:

| Generated file | Purpose |
|---|---|
| `desk.db` | SQLite `requests`, `error_minutes`, `pipeline_report`, and retained `monitors`, `checks`, `incidents` tables |
| `cleaned.parquet` | Clean request columns, nullable byte counts, typed UTC timestamps, compressed Snappy row groups |
| `cleaning_report.json` | Measured row counts, source checksum, rejection reasons, operation counts and privacy-redacted examples |

`requests.source_line` traces a cleaned row to its physical input line without saving visitors. Analytics dates are UTC. Nullable `bytes` preserves unknown values. The `error_minutes` table aggregates five-or-more 5xx events per UTC minute with pandas and a final SQL consolidation across input chunks. A cleaning run uses a new private output directory; failed/interrupted runs are removed, while earlier runs remain untouched. SQLite appends commit in batches within that new directory. Do not open an unfinished run. Concurrent rebuilds into the same directory are unsupported.

The dashboard queries SQLite using bound parameters and SQL aggregates, then calculates rates/reindexes calendar dates with pandas. Cleaning uses `str.extract`, `str.split`, `to_datetime`, `to_numeric`, masks, nullable dtypes, `map`, `duplicated`, and `groupby().agg()`. Small loops handle file chunks, a fixed rule list, reports, and charts, not per-row cleaning or manually implemented aggregates.

## Every repository file

| Path | Purpose |
|---|---|
| `cli.py` | Argparse download/pipeline/serve commands, validation, clean failures, delegation to retained incident CLI |
| `cleaning.py` | Vectorized field extraction, validation, normalization, privacy handling, and 16 operation definitions |
| `pipeline.py` | Checksum download, bounded input chunks, Parquet writer, SQLite loading, report, aggregate queries |
| `parquet_slice.py` | Separate selective Parquet reader and argument CLI |
| `app.py` | Local Flask routes, database-backed Plotly charts, forms, CSRF and output protection |
| `database.py` | Reused P3 SQLite schema/class, CRUD, incident rules, transactions |
| `incident_cli.py` | Reused P3 argparse monitoring interface, renamed to preserve P4's entry point |
| `monitor.py` | Reused P2 HTTP(S) fetcher, HTML parser, hashing, classification |
| `notifications.py` | Reused P3 validated TLS SMTP channel and environment settings |
| `demo_server.py` | Reused local healthy/changed/failed/recovered HTTP demo |
| `templates/base.html` | Shared navigation, flash feedback, page frame |
| `templates/dashboard.html` | Traffic charts, date form, denominators and historical signal table |
| `templates/pipeline.html` | Whole-pipeline evidence page and cleaning ledger |
| `templates/incidents.html` | Live monitor, check and acknowledgement forms |
| `templates/error.html` | Clear date-filter validation feedback |
| `static/style.css` | Responsive dashboard styles, readable tables, focus/empty/error states |
| `sample_access.log` | Small synthetic offline smoke fixture, including malformed rows and missing sizes |
| `tests/test_pipeline.py` | New cleaning/Parquet/SQLite/dashboard/CLI and failure-safety tests |
| `tests/test_database.py` | Retained P3 database and CLI integration regression tests |
| `tests/test_fetch.py` | Retained P2 HTTP/parser tests using a real local server |
| `tests/test_notifications.py` | Retained SMTP tests using mocks, import paths updated for renamed CLI |
| `requirements.txt` | Exact tested direct dependency versions |
| `DATA_SOURCE.md` | Provenance, checksum, redistribution/privacy conditions and source limitations |
| `CLEANING_REPORT.md` | Required step-by-step cleaning report and actual full-run counts |
| `contributions/` | Four correctly named contribution records, requiring each member's actual work |
| `contributions/Anir_N_T_Elhasairi_2309116564_eneerhs.md` | Anir's known request/coordination and Codex assistance record |
| `contributions/Çınar_Sabancı_2409115637_cyh77.md` | Çınar's identity and honest contribution-completion instructions |
| `contributions/Asaad_Asaad_2409115584_asaadalabsi.md` | Asaad's identity and honest contribution-completion instructions |
| `contributions/Bashir_Alzoubi_2409115364_bashir515.md` | Bashir's identity and honest contribution-completion instructions |
| `.gitignore` | Excludes source downloads, generated runs, databases, caches, secrets, archives, presentations |
| `README.md` | Setup, every file, commands, domain rules, testing, safety and limits |

Generated runs, source archives, slide decks, screenshots and study notes stay outside the implementation repo. Do not upload caches or old project outputs.

## Tests

All **53 tests passed** from a fresh public clone on 14 December 2026. CLI help is also checked with Windows CP1252 output encoding.

```console
python -m unittest discover -s tests -v
```

Tests cover real localhost fetching and original incident CLI subprocesses, vectorized cleaning decisions, null/zero distinction, UTC day changes, legacy protocol, duplicates, invalid values, Parquet projection/predicate filtering, SQLite persistence, CSRF, HTML escaping, empty/date-error pages, missing/corrupted inputs, output preservation, line limits, interrupts, SMTP failure preservation, and Project 1's error-minute threshold. SMTP is mocked; tests do not email anyone.

## Team and submission

Anir N T Elhasairi (2309116564, eneerhs), Çınar Sabancı (2409115637, cyh77), Asaad Asaad (2409115584, asaadalabsi), Bashir Alzoubi (2409115364, bashir515). Codex prepared the implementation and documentation at Anir's request, reusing the earlier group code as described above. No teammate implementation or commits are invented. Each member must perform real work, record exactly what they did, and commit from their own account. Contribution templates alone do not meet demonstrated participation.

The repository is public at https://github.com/eneerhs/logsentinel-data-observatory (approved and verified on 14 December 2026). Invitations were sent to cyh77, asaadalabsi and bashir515; acceptance remains their responsibility. Complete genuine contributions, then repeat the clone/test check after any further changes. Blackboard Project 4 was checked directly: **16 December 2026 at 14:20 Istanbul (UTC+3)**, with no late submissions or new attempts after the deadline. Submit the public URL and final PowerPoint once per group. Submission has not been performed by the assistant. Presentation materials belong outside this repo. The presentation must spend at least 70% on cleaning and about 30% on visualization.

## Limits

- Historical access logs show responses recorded by one server. They cannot establish complete uptime, attack identity, response latency, or individual user journeys.
- Only general traffic patterns are analyzed, respecting the archive's privacy request. Visitors and query values are excluded from cleaned storage and evidence examples. Original raw downloads remain local and ignored.
- The 300 MiB expanded input cap and fixed format are intentional. This is a substantial historical dataset, not an unlimited data lake.
- Duplicate-looking records are retained; within-chunk repetition counts are diagnostic and are not a global count.
- The web app binds to localhost, validates form tokens and Host headers, and has no login/user accounts. Do not expose it publicly. It is for trusted local operators and permits their authorized HTTP(S) monitoring destinations.
- No background scheduler, automatic historical-to-live incident conversion, OAuth, STARTTLS, or delivery queue. Flask's development server is for the classroom, not production hosting.
