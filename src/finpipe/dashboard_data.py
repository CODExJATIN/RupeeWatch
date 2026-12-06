from __future__ import annotations

import pandas as pd


def tidy(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.lower() for c in df.columns]
    for c in df.columns:
        if c.endswith(("date", "month", "_at")):
            df[c] = pd.to_datetime(df[c])
        elif df[c].dtype == object:
            converted = pd.to_numeric(df[c], errors="coerce")
            if converted.notna().sum() == df[c].notna().sum():
                df[c] = converted
    return df


def latest_snapshot(daily: pd.DataFrame) -> dict:
    last = daily.sort_values("obs_date").iloc[-1]

    def num(col: str) -> float | None:
        return float(last[col]) if pd.notna(last[col]) else None

    return {
        "date": pd.Timestamp(last["obs_date"]),
        "usd_inr": num("usd_inr"),
        "d1_pct": num("usd_inr_1d_change_pct"),
        "vs_30d_pct": num("vs_30d_avg_pct"),
        "verdict": last["rupee_vs_30d_avg"],
        "us_10y": num("us_10y_yield"),
        "repo": num("repo_rate"),
    }


def window(df: pd.DataFrame, days: int | None, date_col: str = "obs_date") -> pd.DataFrame:
    dates = pd.to_datetime(df[date_col])
    start = pd.Timestamp("2008-06-01") if days is None else dates.max() - pd.Timedelta(days=days)
    return df[dates >= start]
