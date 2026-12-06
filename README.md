# finance-pipeline: Rupee Watch

**Question it answers: what is driving the Indian rupee?**

Pulls currency rates (JSON), US interest rates (CSV) and RBI policy rates (Excel), cleans and
validates them, loads them into **Azure SQL**, migrates them incrementally to **Snowflake**, and
builds a **gold layer** of views that answer the question directly.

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


## Setup
```bash
uv sync --extra dev          # or: pip install -e ".[dev]"
cp .env.example .env         # fill in Azure SQL + Snowflake credentials
```
Azure SQL needs **ODBC Driver 18 for SQL Server** installed locally and your IP allowed in the server firewall.

## Run
```bash
uv run pytest                          # offline tests, no credentials needed
uv run finpipe extract-clean --days 30 # writes data/clean/good.parquet + rejected.csv
uv run finpipe init-db                 # creates Azure SQL + Snowflake schemas
uv run finpipe run-all --days 30       # extract -> clean -> Azure SQL -> Snowflake
uv run finpipe migrate-snowflake       # just the Azure -> Snowflake hop
uv run finpipe report                  # prints the gold views from Snowflake
```
`uv run pytest` also runs the gold SQL locally: sqlglot translates it to DuckDB and checks the results on sample data.

## Design choices
- **Raw landing zone**: API responses are saved as-is, so cleaning bugs can be replayed without re-calling APIs.
- **Idempotent loads**: staging + `MERGE` on `(source, series_id, obs_date)`; re-runs never duplicate.
- **No silent drops**: invalid date, non-numeric/missing, non-positive, future date and duplicate rows go to `ops.rejected_rows` with a reason.
- **Run log**: every run records rows read/loaded/rejected, status and errors in `ops.etl_run_log`.
- **Snowflake as second hop**: reads from Azure SQL by watermark, so both stores stay consistent.

## Excel source: RBI repo rate
RBI's site blocks scripted downloads, so:
1. In a browser, download the policy rates table from RBI's *Handbook of Statistics on the Indian Economy*
   (Table 43, "Major monetary policy rates and reserve requirements") as `.xlsx`.
2. Open it and note the sheet, the header row, and the 0-based positions of the date column and the Repo column.
3. Set `EXCEL_URL` to the file's local path, plus `EXCEL_SHEET`, `EXCEL_HEADER_ROW`, `EXCEL_DATE_COL`, `EXCEL_VALUE_COL`.

Dates are read as DD-MM-YYYY (`EXCEL_DAYFIRST=true`). Rows where the repo rate shows `-` (meaning another
rate changed that day) and title or footer rows are rejected with a reason. Only real repo rate changes reach
the gold layer. Without this file the pipeline still runs, but `RBI_DECISION_IMPACT` stays empty.

## Roadmap
1. Run end to end against real Azure SQL and Snowflake.
2. **Visual layer**, one of:
   - a React app that animates the pipeline (sources → bronze → silver → Azure → Snowflake → gold) with live run stats from `ops.etl_run_log`,
   - a dashboard on the `GOLD` views,
   - a Power BI report connected to Snowflake.
3. Land raw files in Azure Blob/ADLS; schedule with Airflow/Prefect/ADF; reconcile Azure vs Snowflake row counts.
