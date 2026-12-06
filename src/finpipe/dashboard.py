from __future__ import annotations

import time

import altair as alt
import pandas as pd
import streamlit as st

from finpipe.config import Settings
from finpipe.dashboard_data import latest_snapshot, number_format, raw_files, raw_preview, tidy, window

BLUE = "#1553fd"
ORANGE = "#aa5b00"

GOLD_VIEWS = {
    "INR_DAILY": {
        "sql": "SELECT * FROM FINANCE.GOLD.INR_DAILY ORDER BY obs_date DESC",
        "date": "obs_date",
        "answers": "How is the rupee doing each day?",
        "logic": "One row per trading day. 1-day change = today ÷ yesterday − 1 (LAG). 30-day average = this "
                 "row and the 29 trading days before. Above the average = weaker, below = stronger. Repo rate "
                 "= the rate in force that day (range join to the RBI change dates).",
    },
    "MONTHLY_SUMMARY": {
        "sql": "SELECT * FROM FINANCE.GOLD.MONTHLY_SUMMARY ORDER BY month DESC",
        "date": "month",
        "answers": "What happened each month?",
        "logic": "INR_DAILY grouped by month: number of trading days, average / highest / lowest USD→INR, "
                 "volatility = standard deviation of the daily % changes, average EUR→INR and US yield, "
                 "and the repo rate on the month's last day (MAX_BY).",
    },
    "RATES_VS_RUPEE": {
        "sql": "SELECT * EXCLUDE (sort_order) FROM FINANCE.GOLD.RATES_VS_RUPEE ORDER BY sort_order",
        "date": None,
        "answers": "Do US interest rates and the rupee move together?",
        "logic": "Days with both USD→INR and the US 10-year yield. For 4 windows ending on the latest day, "
                 "CORR() on the levels and on the daily changes. +1 = always together, 0 = no link, −1 = "
                 "opposite. Label from the levels: ≥ 0.5 strong, ≥ 0.2 mild, above −0.2 no clear link.",
    },
    "RBI_DECISION_IMPACT": {
        "sql": "SELECT * FROM FINANCE.GOLD.RBI_DECISION_IMPACT ORDER BY decision_date DESC",
        "date": "decision_date",
        "answers": "What did the rupee do around each RBI rate change?",
        "logic": "One row per repo-rate change. Average USD→INR over the 7 calendar days before vs the 7 "
                 "after (decision day skipped). Change % = after ÷ before − 1; above 0 = rupee weakened.",
    },
    "DAILY_WIDE": {
        "sql": "SELECT * FROM FINANCE.GOLD.DAILY_WIDE ORDER BY obs_date DESC",
        "date": "obs_date",
        "answers": "Helper: the daily series side by side, one row per date.",
        "logic": "CLEAN.MARKET_OBSERVATIONS pivoted: one column each for USD→INR (FRED DEXINUS), EUR→INR "
                 "(Frankfurter) and the US 10-year yield (FRED DGS10). Blank = no value that day (holiday).",
    },
    "REPO_RATE_PERIODS": {
        "sql": "SELECT * FROM FINANCE.GOLD.REPO_RATE_PERIODS ORDER BY effective_from DESC",
        "date": "effective_from",
        "answers": "Helper: each RBI repo rate as a date range.",
        "logic": "RBI change dates turned into ranges: effective_to = the next change (LEAD). "
                 "effective_to blank = still in force.",
    },
}


def show_table(df: pd.DataFrame, height: int | None = None, key: str | None = None) -> None:
    cfg = {}
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            fmt = "MMM YYYY" if c == "month" else ("YYYY-MM-DD HH:mm:ss" if c.endswith("_at") else "YYYY-MM-DD")
            cfg[c] = st.column_config.DatetimeColumn(c, format=fmt)
        elif pd.api.types.is_numeric_dtype(df[c]):
            cfg[c] = st.column_config.NumberColumn(c, format=number_format(c))
    st.dataframe(df, hide_index=True, width="stretch", height=height or "auto", column_config=cfg)
    st.download_button(f"Download these {len(df):,} rows as CSV", df.to_csv(index=False).encode(),
                       file_name=f"{key or 'table'}.csv", mime="text/csv", key=f"dl-{key}")


def readable(chart):
    return (chart.configure_axis(labelFontSize=14, titleFontSize=15, grid=True)
            .configure_legend(labelFontSize=14, titleFontSize=14, orient="top")
            .configure_view(strokeWidth=0))


def date_filter(df: pd.DataFrame, col: str, key: str) -> pd.DataFrame:
    dates = pd.to_datetime(df[col])
    lo, hi = dates.min().date(), dates.max().date()
    default_lo = max(lo, (dates.max() - pd.Timedelta(days=365)).date())
    picked = st.date_input("Date range", (default_lo, hi), min_value=lo, max_value=hi, key=key)
    if isinstance(picked, tuple) and len(picked) == 2:
        return df[(dates.dt.date >= picked[0]) & (dates.dt.date <= picked[1])]
    return df


@st.cache_resource
def _sf():
    import snowflake.connector

    from finpipe.config import snowflake_params

    return snowflake.connector.connect(**snowflake_params())


@st.cache_data(ttl=600, show_spinner="Reading Snowflake…")
def sf(sql: str) -> pd.DataFrame:
    cur = _sf().cursor()
    cur.execute(sql)
    return tidy(cur.fetch_pandas_all())


@st.cache_data(ttl=600, show_spinner=False)
def azure(sql: str, as_text: bool = False) -> pd.DataFrame:
    from sqlalchemy import text

    from finpipe.load.azure import engine

    for attempt in range(8):
        try:
            with engine().connect() as c:
                df = pd.read_sql(text(sql), c)
                return df.astype(str) if as_text else tidy(df)
        except Exception:
            if attempt == 7:
                raise
            time.sleep(15)
    raise RuntimeError("unreachable")


def page_overview() -> None:
    st.header("Overview")
    daily = sf(GOLD_VIEWS["INR_DAILY"]["sql"])
    snap = latest_snapshot(daily)
    c = st.columns(5)
    c[0].metric("USD→INR (rupees per dollar)", f"{snap['usd_inr']:.2f}", f"{snap['d1_pct']:+.2f}% on the day",
                delta_color="inverse")
    c[1].metric("vs 30-day average", f"{snap['vs_30d_pct']:+.2f}%")
    c[2].metric("US 10-year yield", f"{snap['us_10y']:.2f}%" if snap["us_10y"] is not None else "n/a")
    c[3].metric("RBI repo rate", f"{snap['repo']:.2f}%" if snap["repo"] is not None else "n/a")
    c[4].metric("Latest data", snap["date"].strftime("%d %b %Y"))
    st.caption(f"Rupee is **{snap['verdict']}**. Higher USD→INR = weaker rupee.")

    st.subheader("Last 15 trading days (INR_DAILY)")
    show_table(daily.head(15), key="overview-daily")

    left, right = st.columns(2)
    with left:
        st.subheader("US yields vs rupee (RATES_VS_RUPEE)")
        show_table(sf(GOLD_VIEWS["RATES_VS_RUPEE"]["sql"]), key="overview-rates")
    with right:
        st.subheader("Latest RBI decisions (RBI_DECISION_IMPACT)")
        show_table(sf(GOLD_VIEWS["RBI_DECISION_IMPACT"]["sql"]).head(8)[
            ["decision_date", "decision", "new_repo_rate", "usd_inr_avg_7d_before", "usd_inr_avg_7d_after",
             "usd_inr_change_pct", "rupee_reaction"]], key="overview-rbi")


def page_gold() -> None:
    st.header("Gold views")
    name = st.radio("View", list(GOLD_VIEWS), horizontal=True)
    meta = GOLD_VIEWS[name]
    st.markdown(f"**Answers:** {meta['answers']}")
    st.info(f"**How it's built:** {meta['logic']}")
    df = sf(meta["sql"])
    if meta["date"]:
        df = date_filter(df, meta["date"], key=f"range-{name}")
    st.write(f"**{len(df):,} rows**, newest first")
    show_table(df, height=560, key=name.lower())

    if name in ("INR_DAILY", "DAILY_WIDE", "RBI_DECISION_IMPACT") and len(df):
        with st.expander("Show as a chart"):
            if name == "RBI_DECISION_IMPACT":
                ch = alt.Chart(df).mark_bar(size=14).encode(
                    x=alt.X("decision_date:T", title="RBI decision date"),
                    y=alt.Y("usd_inr_change_pct:Q", title="USD→INR change in the week after (%)"),
                    color=alt.Color("decision:N", scale=alt.Scale(domain=["hike", "cut"], range=[ORANGE, BLUE])),
                    tooltip=list(df.columns))
            else:
                ch = alt.Chart(df).mark_line(color=BLUE, strokeWidth=2.5).encode(
                    x=alt.X("obs_date:T", title=None),
                    y=alt.Y("usd_inr:Q", title="Rupees per US dollar", scale=alt.Scale(zero=False)),
                    tooltip=list(df.columns))
            st.altair_chart(readable(ch.properties(height=420)), width="stretch")


def page_clean() -> None:
    st.header("Clean data (Snowflake CLEAN.MARKET_OBSERVATIONS)")
    st.caption("Every validated number from all three sources, in one long table: source, series, date, value.")
    summary = sf("SELECT source, series_id, COUNT(*) AS rows_, MIN(obs_date) AS first_date, "
                 "MAX(obs_date) AS last_date, MIN(value) AS min_value, MAX(value) AS max_value "
                 "FROM FINANCE.CLEAN.MARKET_OBSERVATIONS GROUP BY 1, 2 ORDER BY 1, 2")
    st.subheader("What's loaded, per series")
    show_table(summary.rename(columns={"rows_": "rows"}), key="clean-summary")

    st.subheader("Browse rows")
    series = st.multiselect("Series", summary["series_id"].tolist(), default=["DEXINUS", "EURINR", "REPO_RATE"])
    if not series:
        st.warning("Pick at least one series.")
        return
    ids = ", ".join(f"'{s}'" for s in series if s.replace("_", "").isalnum())
    rows = sf("SELECT source, series_id, obs_date, value, updated_at FROM FINANCE.CLEAN.MARKET_OBSERVATIONS "
              f"WHERE series_id IN ({ids}) ORDER BY obs_date DESC, series_id")
    rows = date_filter(rows, "obs_date", key="clean-range")
    st.write(f"**{len(rows):,} rows**")
    show_table(rows, height=560, key="clean-rows")


def page_azure() -> None:
    st.header("Azure SQL: run diary and rejected rows")
    st.caption("ops.etl_run_log has one row per pipeline run; ops.rejected_rows keeps every row that failed a "
               "check, with the reason. A paused Azure database can take about a minute to wake up.")
    if not st.session_state.get("azure_loaded") and not st.button("Load from Azure SQL", type="primary"):
        return
    st.session_state["azure_loaded"] = True
    with st.spinner("Connecting to Azure SQL (waking it up if it's paused)…"):
        try:
            runs = azure("SELECT run_id, status, rows_read, rows_loaded, rows_rejected, started_at, finished_at, "
                         "error FROM ops.etl_run_log ORDER BY started_at DESC")
        except Exception as exc:
            st.error(f"Could not reach Azure SQL: {str(exc)[:300]}")
            return
    st.subheader(f"Run diary ({len(runs)} runs)")
    show_table(runs, key="azure-runs")

    last = runs[runs.status == "success"].run_id.iloc[0] if (runs.status == "success").any() else None
    if last is None:
        return
    st.subheader("Rejected rows in the latest successful run")
    reasons = azure("SELECT source, series_id, reject_reason, COUNT(*) AS rows_ FROM ops.rejected_rows "
                    f"WHERE run_id = '{last}' GROUP BY source, series_id, reject_reason ORDER BY rows_ DESC")
    show_table(reasons.rename(columns={"rows_": "rows"}), key="azure-reasons")
    detail = azure("SELECT source, series_id, obs_date, value, reject_reason FROM ops.rejected_rows "
                   f"WHERE run_id = '{last}' ORDER BY source, series_id, obs_date", as_text=True)
    st.caption("obs_date and value are shown exactly as they arrived: “-” is RBI's “no change”, a blank "
               "value is a FRED holiday, and text in obs_date is a title or note row from the RBI sheet.")
    pick = st.selectbox("Reason", ["all"] + sorted(detail.reject_reason.unique().tolist()))
    if pick != "all":
        detail = detail[detail.reject_reason == pick]
    st.write(f"**{len(detail):,} rows**")
    show_table(detail, height=480, key="azure-rejects")


def page_raw() -> None:
    st.header("Raw files (bronze layer, data/raw)")
    st.caption("Files exactly as downloaded, before any cleaning. Excel sheets show every cell, including the "
               "title, header and note rows that cleaning later rejects.")
    files = raw_files(Settings().raw_dir)
    if files.empty:
        st.warning("No raw files yet. Run `uv run finpipe extract-clean` first.")
        return
    show_table(files.drop(columns="path"), key="raw-files")
    labels = [f"{r.source} / {r.landed_on} / {r.file}" for r in files.itertuples()]
    choice = st.selectbox("Open a file", range(len(labels)), format_func=lambda i: labels[i])
    for title, table in raw_preview(files.path.iloc[choice]).items():
        st.subheader(title)
        st.dataframe(table, hide_index=True, width="stretch", height=420)


PAGES = {
    "Overview": page_overview,
    "Gold views": page_gold,
    "Clean data (Snowflake)": page_clean,
    "Azure SQL: runs and rejects": page_azure,
    "Raw files (bronze)": page_raw,
}


def main() -> None:
    st.set_page_config(page_title="Rupee Watch", layout="wide")
    st.title("Rupee Watch")
    st.caption("What is driving the Indian rupee? Browse the data at every step of the pipeline.")
    with st.sidebar:
        page = st.radio("Page", list(PAGES))
        st.divider()
        st.caption("Raw files → clean data → Azure SQL → Snowflake → gold views. "
                   "Snowflake data is cached for 10 minutes.")
        if st.button("Refresh data"):
            st.cache_data.clear()
    try:
        PAGES[page]()
    except Exception as exc:
        st.error(f"Could not load this page: {str(exc)[:500]}")


if __name__ == "__main__":
    main()
