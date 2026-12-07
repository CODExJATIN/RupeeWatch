# finance-pipeline: Rupee Watch

[![tests](https://github.com/CODExJATIN/finance-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/CODExJATIN/finance-pipeline/actions/workflows/tests.yml)

**Question it answers: what is driving the Indian rupee?**

Pulls currency rates (JSON), US interest rates (CSV) and RBI policy rates (Excel), cleans and
validates them, loads them into **Azure SQL**, migrates them incrementally to **Snowflake**, and
builds a **gold layer** of views that answer the question directly.

## Architecture
![Rupee Watch architecture: data sources are ingested by Python into raw files (bronze), cleaned and merged into Azure SQL (silver), copied incrementally to Snowflake gold views (gold), and reported in Streamlit and Snowsight](docs/architecture.png)

The same flow in detail:

```
Frankfurter FX (JSON) ─┐
FRED series   (CSV)  ──┼─> data/raw/<source>/<date>/  (landing, untouched)
Any .xlsx     (Excel) ─┘          │ parse -> common long format (source, series_id, obs_date, value)
                                  │ clean/validate -> good rows + rejected rows (with reason)
                                  ▼
Azure SQL:  stg.market_observations ──MERGE──> core.market_observations
            ops.etl_run_log, ops.rejected_rows
                                  │ incremental by updated_at watermark
                                  ▼
Snowflake:  RAW.MARKET_OBSERVATIONS_STG ──MERGE──> CLEAN.MARKET_OBSERVATIONS
            OPS.WATERMARK                                   │
                                                            ▼
            GOLD.INR_DAILY · GOLD.MONTHLY_SUMMARY · GOLD.RATES_VS_RUPEE · GOLD.RBI_DECISION_IMPACT
```

| Layer | Where | What |
|---|---|---|
| Bronze | `data/raw/` | API responses exactly as received |
| Silver | `CLEAN.MARKET_OBSERVATIONS` | validated, deduplicated, one long format |
| Gold | `GOLD.*` views | answers: trends, monthly summary, US rates vs rupee, RBI decision impact |

## Gold layer (`sql/snowflake/002_gold.sql`)
A higher USD→INR number means a **weaker** rupee.

| View | Answers |
|---|---|
| `INR_DAILY` | How is the rupee doing today? Daily USD→INR, 1-day change, 30-trading-day average, EUR→INR, US 10Y yield, RBI repo rate in force |
| `MONTHLY_SUMMARY` | What happened each month? Average, high, low, volatility, average yield, repo rate at month end |
| `RATES_VS_RUPEE` | Do US interest rates and the rupee move together? Correlation over 30 days, 90 days, 1 year and 5 years, as levels and as daily changes, with a plain-English reading |
| `RBI_DECISION_IMPACT` | What did the rupee do around each RBI rate change? Average USD→INR 7 days before vs 7 days after |

They're views, so they always reflect the latest load with no refresh step. `finpipe init-db` creates them,
and `finpipe report` prints them in the terminal. Correlation shows that two series moved together,
not that one caused the other.

## Project structure
```
src/finpipe/
├── cli.py                 # `finpipe` commands: extract-clean, init-db, run-all, check, report
├── config.py              # settings from .env, connection details, SQL_DIR
├── extract/               # bronze: download each source untouched, parse to the long format
│   ├── common.py          #   COLUMNS (source, series_id, obs_date, value), HTTP retries, landing zone
│   ├── frankfurter.py     #   JSON: ECB exchange rates
│   ├── fred.py            #   CSV: US 10Y yield, USD→INR
│   └── rbi_excel.py       #   Excel: RBI Table 40 repo rate
├── transform/
│   └── clean.py           # silver: validate; good rows + rejected rows with a reason
├── load/
│   ├── azure.py           # Azure SQL: staging -> MERGE -> core, run log, connection retry
│   ├── snowflake.py       # Snowflake: incremental by watermark, schemas, report queries
│   └── reconcile.py       # row counts per series, Azure vs Snowflake
├── dashboard/
│   ├── app.py             # Streamlit pages
│   └── data.py            # pure helpers (formatting, raw-file preview), unit tested
└── utils/
    └── sql.py             # split a .sql script into statements
sql/azure/                 # Azure SQL schema and MERGE
sql/snowflake/             # Snowflake setup, GOLD views, Snowsight tile queries
tests/                     # mirrors src/finpipe: extract/, transform/, load/, dashboard/, plus test_gold.py
```

## Setup
```bash
uv sync --extra dev          # or: pip install -e ".[dev]"
cp .env.example .env         # fill in Azure SQL + Snowflake credentials
```
- **Azure SQL** needs **ODBC Driver 18 for SQL Server** installed locally and your IP allowed in the server
  firewall. `AZURE_SQL_DATABASE` is the database's real name (an Azure free-offer database is called something
  like `free-sql-db-1234567`). A serverless database pauses when idle and answers "Login timeout expired" for
  about a minute while it resumes; the pipeline retries the connection (up to ~2 minutes) instead of failing.
- **Snowflake** signs in with a password or a key pair (`SNOWFLAKE_PRIVATE_KEY_FILE`, an unencrypted `.p8`).
  A role that only owns the `FINANCE` database is enough: `init-db` skips `CREATE DATABASE` when it already exists.

## Run
```bash
uv run pytest                          # offline tests, no credentials needed
uv run finpipe extract-clean --days 30 # writes data/clean/good.parquet + rejected.csv
uv run finpipe init-db                 # creates Azure SQL + Snowflake schemas
uv run finpipe run-all --days 30       # extract -> clean -> Azure SQL -> Snowflake -> row-count check
uv run finpipe migrate-snowflake       # just the Azure -> Snowflake hop
uv run finpipe check                   # rows per series in Azure SQL vs Snowflake; exit 1 on a mismatch
uv run finpipe report                  # prints the gold views from Snowflake
```
GitHub Actions runs the offline tests on every push (Python 3.12 and 3.14).
`uv run pytest` also runs the gold SQL locally: sqlglot translates it to DuckDB and checks the results on sample data.
The first load needs history: `run-all --days 1826` backfills 5 years of FX. After that, `--days 30` is enough
because loads merge rather than replace. (FRED always returns its full history.)

## Dashboards
**Streamlit** (runs locally, reads the Snowflake GOLD views only, so it never wakes Azure SQL):
```bash
uv sync --extra dashboard
uv run --extra dashboard streamlit run src/finpipe/dashboard/app.py   # opens http://localhost:8501
```
It shows the data at every layer as readable tables (numbers formatted, date filters, CSV download):
- **Overview**: latest rate, yield and repo rate, the last 15 trading days, correlations, latest RBI decisions.
- **Gold views**: each view in full, with a one-line note on how it's built; a chart is optional.
- **Clean data**: every validated row in Snowflake, filtered by series and date, plus counts per series.
- **Azure SQL**: the run diary and the latest run's rejected rows, with the original text that failed.
  Loads on a button press, because a paused Azure database takes about a minute to wake.
- **Raw files**: each landed file exactly as downloaded (the RBI sheets cell by cell).

Snowflake data is cached for 10 minutes (the sidebar has a refresh button).

**Snowsight** (Snowflake's web UI, nothing to install): `sql/snowflake/snowsight_dashboard.sql` has one
query per tile and the chart to pick for each. Your own Snowflake user needs `FINPIPE_ROLE`
(`GRANT ROLE FINPIPE_ROLE TO USER <you>;` as ACCOUNTADMIN).

## What the data says so far
- The rupee weakened from about 75 to about 94 per dollar between Dec 2021 and 2026.
- Over 5 years, higher US 10-year yields went with a weaker rupee (correlation 0.77 on levels, 0.09 on daily changes).
- USD→INR and EUR→INR moved almost in lockstep (0.92), so it is the rupee weakening, not only a strong dollar.
- The rupee mostly weakened after RBI hikes (2022–23) and cuts (2025) alike: RBI moves weren't the main driver.

## Design choices
- **Raw landing zone**: API responses are saved as-is, so cleaning bugs can be replayed without re-calling APIs.
- **Idempotent loads**: staging + `MERGE` on `(source, series_id, obs_date)`; re-runs never duplicate.
- **No silent drops**: invalid date, non-numeric/missing, non-positive, future date and duplicate rows go to `ops.rejected_rows` with a reason.
- **Run log**: every run records rows read/loaded/rejected, status and errors in `ops.etl_run_log`.
- **Snowflake as second hop**: reads from Azure SQL by watermark, so both stores stay consistent.

## Excel source: RBI repo rate
RBI's site blocks scripted downloads, so:
1. In a browser, download the policy rates table from RBI's *Handbook of Statistics on the Indian Economy*
   (Table 40, "Major monetary policy rates and reserve requirements") as `.xlsx`. The link changes with
   each yearly edition.
2. Save it as `data/source/rbi_policy_rates_table40.xlsx` and set `EXCEL_URL` to that path.

The defaults match the 2026 edition: `EXCEL_SHEET=all` (the table spans two sheets, 2008–2017 and 2017
onwards), header row 5, date in column 1, repo rate in column 3 (column 0 is empty). If a new edition moves
columns, change `EXCEL_DATE_COL` / `EXCEL_VALUE_COL`.

Real Excel date cells are used as they are; `EXCEL_DAYFIRST=true` only applies to dates stored as text
(DD-MM-YYYY). Rows where the repo rate shows `-` (meaning another rate changed that day) and title or
footer rows are rejected with a reason, so only real repo rate changes (56 since 2008) reach the gold layer.
Without this file the pipeline still runs, but `RBI_DECISION_IMPACT` stays empty.

## Roadmap
- [x] Run end to end against real Azure SQL and Snowflake.
- [x] Dashboards: Streamlit app and Snowsight tiles on the `GOLD` views.
- [x] Tests in CI; retry the Azure connection while a paused database resumes; reconcile Azure vs Snowflake row counts.
- [ ] Schedule daily runs (cron or GitHub Actions).
- [ ] Optional: Power BI on Snowflake (needs Windows), a React app animating the pipeline from `ops.etl_run_log`,
      landing raw files in Azure Blob/ADLS.
