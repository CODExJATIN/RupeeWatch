from __future__ import annotations

from pathlib import Path

import pandas as pd
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
from sqlalchemy import text

from .config import snowflake_params
from .utils.sql import split_sql
from .load_azure import engine

SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "snowflake"


def setup_statements(script: str, database_exists: bool) -> list[str]:
    stmts = split_sql(script)
    if database_exists:
        stmts = [s for s in stmts if not s.upper().lstrip().startswith("CREATE DATABASE")]
    return stmts


def init_schema() -> None:
    conn = snowflake.connector.connect(**snowflake_params())
    try:
        exists = bool(conn.cursor().execute("SHOW DATABASES LIKE 'FINANCE'").fetchall())
        for name in ("001_setup.sql", "002_gold.sql"):
            for stmt in setup_statements((SQL_DIR / name).read_text(), exists):
                conn.cursor().execute(stmt)
    finally:
        conn.close()


REPORT_QUERIES = {
    "Latest rupee snapshot": "SELECT * FROM FINANCE.GOLD.INR_DAILY ORDER BY obs_date DESC LIMIT 5",
    "Last 6 months": "SELECT * FROM FINANCE.GOLD.MONTHLY_SUMMARY ORDER BY month DESC LIMIT 6",
    "US 10Y yield vs USD->INR": "SELECT * EXCLUDE (sort_order) FROM FINANCE.GOLD.RATES_VS_RUPEE ORDER BY sort_order",
    "RBI decisions and rupee reaction": "SELECT * FROM FINANCE.GOLD.RBI_DECISION_IMPACT ORDER BY decision_date DESC LIMIT 10",
}


def report() -> dict[str, pd.DataFrame]:
    conn = snowflake.connector.connect(**snowflake_params())
    try:
        out = {}
        for title, sql in REPORT_QUERIES.items():
            cur = conn.cursor()
            cur.execute(sql)
            out[title] = pd.DataFrame(cur.fetchall(), columns=[c[0].lower() for c in cur.description])
        return out
    finally:
        conn.close()


def migrate() -> int:
    conn = snowflake.connector.connect(**snowflake_params())
    try:
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(MAX(last_updated_at), '1900-01-01'::TIMESTAMP_NTZ) FROM FINANCE.OPS.WATERMARK")
        wm = cur.fetchone()[0]
        # Azure DATETIME2 keeps 100ns, but the watermark round-trips through Python (microseconds),
        # so it is truncated: 15:12:38.0550433 is stored as .055043. A plain `updated_at > :wm`
        # would then re-migrate the last batch forever. Rows already migrated are < wm + 1us.
        with engine().connect() as c:
            df = pd.read_sql(
                text("SELECT source, series_id, obs_date, value, updated_at FROM core.market_observations "
                     "WHERE updated_at >= DATEADD(MICROSECOND, 1, CAST(:wm AS DATETIME2(7)))"),
                c, params={"wm": wm})
        if df.empty:
            return 0
        df.columns = [c.upper() for c in df.columns]
        cur.execute("TRUNCATE TABLE FINANCE.RAW.MARKET_OBSERVATIONS_STG")
        write_pandas(conn, df, "MARKET_OBSERVATIONS_STG", database="FINANCE", schema="RAW")
        cur.execute("""
            MERGE INTO FINANCE.CLEAN.MARKET_OBSERVATIONS t
            USING FINANCE.RAW.MARKET_OBSERVATIONS_STG s
              ON t.SOURCE=s.SOURCE AND t.SERIES_ID=s.SERIES_ID AND t.OBS_DATE=s.OBS_DATE
            WHEN MATCHED THEN UPDATE SET VALUE=s.VALUE, UPDATED_AT=s.UPDATED_AT
            WHEN NOT MATCHED THEN INSERT (SOURCE,SERIES_ID,OBS_DATE,VALUE,UPDATED_AT)
              VALUES (s.SOURCE,s.SERIES_ID,s.OBS_DATE,s.VALUE,s.UPDATED_AT)""")
        cur.execute("INSERT INTO FINANCE.OPS.WATERMARK(last_updated_at, rows_migrated) VALUES (%s, %s)",
                    (df["UPDATED_AT"].max().to_pydatetime(), len(df)))
        return len(df)
    finally:
        conn.close()
