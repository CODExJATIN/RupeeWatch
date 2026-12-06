from __future__ import annotations

import datetime as dt

import altair as alt
import pandas as pd
import streamlit as st

from finpipe.dashboard_data import latest_snapshot, tidy, window

RUPEE = "#1553fd"
YIELD = "#aa5b00"
HIKE = "#aa5b00"
CUT = "#1553fd"

RANGES = {"1 year": 365, "5 years": 1826, "10 years": 3652, "Since 2008": None}


@st.cache_resource
def _conn():
    import snowflake.connector

    from finpipe.config import snowflake_params

    return snowflake.connector.connect(**snowflake_params())


@st.cache_data(ttl=600, show_spinner=False)
def query(sql: str) -> pd.DataFrame:
    cur = _conn().cursor()
    cur.execute(sql)
    return tidy(cur.fetch_pandas_all())


def load_all() -> dict[str, pd.DataFrame]:
    return {
        "daily": query("SELECT * FROM FINANCE.GOLD.INR_DAILY ORDER BY obs_date"),
        "monthly": query("SELECT * FROM FINANCE.GOLD.MONTHLY_SUMMARY ORDER BY month DESC"),
        "rates": query("SELECT * FROM FINANCE.GOLD.RATES_VS_RUPEE ORDER BY sort_order"),
        "rbi": query("SELECT * FROM FINANCE.GOLD.RBI_DECISION_IMPACT ORDER BY decision_date"),
        "wide": query("SELECT * FROM FINANCE.GOLD.DAILY_WIDE "
                      "WHERE usd_inr IS NOT NULL AND us_10y_yield IS NOT NULL ORDER BY obs_date"),
        "loads": query("SELECT migrated_at, rows_migrated, last_updated_at FROM FINANCE.OPS.WATERMARK "
                       "ORDER BY migrated_at DESC LIMIT 10"),
        "series": query("SELECT source, series_id, COUNT(*) AS rows_, MIN(obs_date) AS first_date, "
                        "MAX(obs_date) AS last_date FROM FINANCE.CLEAN.MARKET_OBSERVATIONS "
                        "GROUP BY 1, 2 ORDER BY 1, 2"),
    }


def rupee_chart(daily: pd.DataFrame, rbi: pd.DataFrame) -> alt.LayerChart:
    base = alt.Chart(daily).encode(x=alt.X("obs_date:T", title=None))
    line = base.mark_line(color=RUPEE, strokeWidth=2).encode(
        y=alt.Y("usd_inr:Q", title="Rupees per US dollar", scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("obs_date:T", title="Date"), alt.Tooltip("usd_inr:Q", title="USD→INR"),
                 alt.Tooltip("repo_rate:Q", title="Repo rate")])
    avg = base.mark_line(color="#6c737a", strokeDash=[6, 4], strokeWidth=1.5).encode(y="usd_inr_30d_avg:Q")
    rules = alt.Chart(rbi).mark_rule(strokeWidth=1.5, opacity=0.6).encode(
        x="decision_date:T",
        color=alt.Color("decision:N", title="RBI decision",
                        scale=alt.Scale(domain=["hike", "cut"], range=[HIKE, CUT])),
        tooltip=[alt.Tooltip("decision_date:T", title="RBI decision"), "decision:N",
                 alt.Tooltip("new_repo_rate:Q", title="New repo rate")])
    return alt.layer(rules, line, avg).properties(height=380)


def yield_vs_rupee_chart(wide: pd.DataFrame) -> alt.LayerChart:
    base = alt.Chart(wide).encode(x=alt.X("obs_date:T", title=None))
    rupee = base.mark_line(color=RUPEE, strokeWidth=2).encode(
        y=alt.Y("usd_inr:Q", title="USD→INR (blue)", scale=alt.Scale(zero=False),
                axis=alt.Axis(titleColor=RUPEE)))
    yld = base.mark_line(color=YIELD, strokeWidth=2).encode(
        y=alt.Y("us_10y_yield:Q", title="US 10Y yield % (orange)", scale=alt.Scale(zero=False),
                axis=alt.Axis(titleColor=YIELD)))
    return alt.layer(rupee, yld).resolve_scale(y="independent").properties(height=340)


def rbi_impact_chart(rbi: pd.DataFrame) -> alt.Chart:
    return alt.Chart(rbi).mark_bar().encode(
        x=alt.X("decision_date:T", title=None),
        y=alt.Y("usd_inr_change_pct:Q", title="USD→INR change, week after vs before (%)"),
        color=alt.Color("decision:N", title="Decision",
                        scale=alt.Scale(domain=["hike", "cut"], range=[HIKE, CUT])),
        tooltip=[alt.Tooltip("decision_date:T", title="Date"), "decision:N",
                 alt.Tooltip("change_pct_points:Q", title="Change (pp)"),
                 alt.Tooltip("usd_inr_avg_7d_before:Q", title="Avg before"),
                 alt.Tooltip("usd_inr_avg_7d_after:Q", title="Avg after"),
                 alt.Tooltip("usd_inr_change_pct:Q", title="Change %"), "rupee_reaction:N"],
    ).properties(height=320)


def main() -> None:
    st.set_page_config(page_title="Rupee Watch", layout="wide")
    st.title("Rupee Watch")
    st.caption("What is driving the Indian rupee? Live from the Snowflake GOLD views. "
               "Higher USD→INR means a weaker rupee.")

    try:
        data = load_all()
    except Exception as exc:
        st.error(f"Could not read Snowflake: {exc}")
        st.stop()

    snap = latest_snapshot(data["daily"])
    c = st.columns(5)
    c[0].metric("USD→INR", f"{snap['usd_inr']:.2f}", f"{snap['d1_pct']:+.2f}% on the day",
                delta_color="inverse")
    c[1].metric("vs 30-day average", f"{snap['vs_30d_pct']:+.2f}%", snap["verdict"], delta_color="off")
    c[2].metric("US 10Y yield", f"{snap['us_10y']:.2f}%" if snap["us_10y"] is not None else "n/a")
    c[3].metric("RBI repo rate", f"{snap['repo']:.2f}%" if snap["repo"] is not None else "n/a")
    c[4].metric("Latest data", snap["date"].strftime("%d %b %Y"))

    span = st.radio("Time range", list(RANGES), index=1, horizontal=True)
    days = RANGES[span]

    tab_rupee, tab_rates, tab_rbi, tab_month, tab_pipe = st.tabs(
        ["Rupee", "US rates vs rupee", "RBI decisions", "Monthly", "Pipeline"])

    with tab_rupee:
        st.subheader("USD→INR with its 30-day average and RBI decisions")
        st.altair_chart(rupee_chart(window(data["daily"], days), window(data["rbi"], days, "decision_date")),
                        width="stretch")
        st.caption("Solid blue: USD→INR. Dashed grey: 30-trading-day average. "
                   "Vertical lines: RBI repo rate changes (orange = hike, blue = cut).")

    with tab_rates:
        st.subheader("Do US interest rates and the rupee move together?")
        st.altair_chart(yield_vs_rupee_chart(window(data["wide"], days)), width="stretch")
        st.dataframe(data["rates"].drop(columns="sort_order"), hide_index=True, width="stretch")
        st.caption("Correlation: +1 = always move together, 0 = no link, −1 = opposite. "
                   "'Levels' can be inflated by long trends; 'daily changes' is the stricter test. "
                   "Correlation is not cause.")

    with tab_rbi:
        st.subheader("What did the rupee do in the week after each RBI change?")
        rbi = window(data["rbi"], days, "decision_date")
        st.altair_chart(rbi_impact_chart(rbi), width="stretch")
        st.caption("Bar above zero = dollar dearer after the decision = rupee weakened.")
        st.dataframe(rbi.sort_values("decision_date", ascending=False), hide_index=True,
                     width="stretch")

    with tab_month:
        st.subheader("Monthly summary")
        m = window(data["monthly"], days, "month").copy()
        m["month"] = m["month"].dt.strftime("%b %Y")
        st.dataframe(m, hide_index=True, width="stretch")

    with tab_pipe:
        st.subheader("What's loaded")
        st.dataframe(data["series"], hide_index=True, width="stretch")
        st.subheader("Latest loads into Snowflake (OPS.WATERMARK)")
        st.dataframe(data["loads"], hide_index=True, width="stretch")
        st.caption(f"Page data cached for 10 minutes. Rendered {dt.datetime.now():%d %b %Y %H:%M}.")


if __name__ == "__main__":
    main()
