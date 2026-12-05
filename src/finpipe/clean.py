from __future__ import annotations

import pandas as pd

from .extract import COLUMNS


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = df.copy()
    df["source"] = df["source"].astype(str).str.strip().str.lower()
    df["series_id"] = df["series_id"].astype(str).str.strip().str.upper()
    df["obs_date"] = pd.to_datetime(df["obs_date"], errors="coerce").dt.date
    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    reason = pd.Series("", index=df.index)
    reason[df["obs_date"].isna()] = "invalid_date"
    reason[(reason == "") & df["value"].isna()] = "missing_or_non_numeric_value"
    reason[(reason == "") & (df["value"] <= 0)] = "non_positive_value"
    reason[(reason == "") & (df["obs_date"] > pd.Timestamp.today().date())] = "future_date"
    reason[(reason == "") & df["series_id"].isin(["", "NAN"])] = "missing_series_id"

    bad = df[reason != ""].assign(reject_reason=reason[reason != ""])
    good = df[reason == ""][COLUMNS]
    dup = good.duplicated(subset=["source", "series_id", "obs_date"], keep="last")
    if dup.any():
        bad = pd.concat([bad, good[dup].assign(reject_reason="duplicate_key")])
        good = good[~dup]
    return good.reset_index(drop=True), bad.reset_index(drop=True)
