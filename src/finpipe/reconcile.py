from __future__ import annotations

import pandas as pd

KEY = ["source", "series_id"]
COUNT_SQL = "SELECT source, series_id, COUNT(*) AS n FROM {table} GROUP BY source, series_id"


def compare_counts(azure: pd.DataFrame, snowflake: pd.DataFrame) -> pd.DataFrame:
    a = azure.rename(columns=str.lower).rename(columns={"n": "azure_rows"})
    s = snowflake.rename(columns=str.lower).rename(columns={"n": "snowflake_rows"})
    out = a.merge(s, on=KEY, how="outer").fillna({"azure_rows": 0, "snowflake_rows": 0})
    out[["azure_rows", "snowflake_rows"]] = out[["azure_rows", "snowflake_rows"]].astype(int)
    out["difference"] = out["azure_rows"] - out["snowflake_rows"]
    out["status"] = out["difference"].map(lambda d: "ok" if d == 0 else "mismatch")
    return out.sort_values(KEY).reset_index(drop=True)


def reconcile() -> pd.DataFrame:
    import snowflake.connector
    from sqlalchemy import text

    from .config import snowflake_params
    from .load_azure import engine

    with engine().connect() as c:
        azure = pd.read_sql(text(COUNT_SQL.format(table="core.market_observations")), c)
    conn = snowflake.connector.connect(**snowflake_params())
    try:
        cur = conn.cursor()
        cur.execute(COUNT_SQL.format(table="FINANCE.CLEAN.MARKET_OBSERVATIONS"))
        sf = pd.DataFrame(cur.fetchall(), columns=["source", "series_id", "n"])
    finally:
        conn.close()
    return compare_counts(azure, sf)


def summary(result: pd.DataFrame) -> str:
    bad = result[result.status != "ok"]
    if bad.empty:
        return f"row counts match: {int(result.azure_rows.sum()):,} rows in Azure SQL and Snowflake " \
               f"across {len(result)} series"
    return "row counts differ for " + ", ".join(
        f"{r.source}/{r.series_id} (Azure {r.azure_rows:,}, Snowflake {r.snowflake_rows:,})"
        for r in bad.itertuples())
