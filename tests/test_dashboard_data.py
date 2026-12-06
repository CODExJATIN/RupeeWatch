import decimal

import pandas as pd

from finpipe.dashboard_data import latest_snapshot, tidy, window


def test_tidy_lowercases_and_converts_snowflake_types():
    raw = pd.DataFrame({"OBS_DATE": ["2025-12-05"], "USD_INR": [decimal.Decimal("89.97")],
                        "DECISION": ["cut"]})
    df = tidy(raw)
    assert list(df.columns) == ["obs_date", "usd_inr", "decision"]
    assert df.usd_inr.iloc[0] == 89.97 and df.decision.iloc[0] == "cut"
    assert pd.api.types.is_datetime64_any_dtype(df.obs_date)


def test_latest_snapshot_uses_newest_row_and_handles_missing_values():
    daily = pd.DataFrame({
        "obs_date": pd.to_datetime(["2026-11-23", "2026-11-20"]),
        "usd_inr": [92.91, 92.67], "usd_inr_1d_change_pct": [0.259, -0.665],
        "vs_30d_avg_pct": [-1.7, -2.088], "rupee_vs_30d_avg": ["stronger than 30d avg"] * 2,
        "us_10y_yield": [None, 4.92], "repo_rate": [5.25, 5.25]})
    snap = latest_snapshot(daily)
    assert snap["usd_inr"] == 92.91 and snap["d1_pct"] == 0.259
    assert snap["us_10y"] is None and snap["repo"] == 5.25


def test_window_keeps_rows_within_days_of_latest():
    df = pd.DataFrame({"obs_date": pd.to_datetime(["2020-01-01", "2026-01-01", "2026-12-01"])})
    assert len(window(df, 365)) == 2
    assert len(window(df, None)) == 3
