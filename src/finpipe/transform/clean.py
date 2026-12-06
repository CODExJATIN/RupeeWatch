from __future__ import annotations

import pandas as pd

from ..extract import COLUMNS


def _as_text(s: pd.Series) -> pd.Series:
    return s.map(lambda v: "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = df.copy()
    # Keep what arrived, so a rejected row shows the original text ("-", "Notes : ...", a blank)
    # instead of the NaN/NaT it turns into after conversion.
    raw_date, raw_value = _as_text(df["obs_date"]), _as_text(df["value"])
    df["source"] = df["source"].astype(str).str.strip().str.lower()
    df["series_id"] = df["series_id"].astype(str).str.strip().str.upper()
    # Compare dates as timestamps: if no date parses, pandas keeps datetime64 dtype after .dt.date,
    # and comparing that to a datetime.date raises instead of rejecting the rows.
    parsed = pd.to_datetime(df["obs_date"], format="ISO8601", errors="coerce")
    df["obs_date"] = parsed.dt.date
    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    reason = pd.Series("", index=df.index)
    reason[parsed.isna()] = "invalid_date"
    reason[(reason == "") & df["value"].isna()] = "missing_or_non_numeric_value"
    reason[(reason == "") & (df["value"] <= 0)] = "non_positive_value"
    reason[(reason == "") & (parsed > pd.Timestamp.today().normalize())] = "future_date"
    reason[(reason == "") & df["series_id"].isin(["", "NAN"])] = "missing_series_id"

    rejected = reason != ""
    bad = df[rejected].assign(obs_date=raw_date[rejected], value=raw_value[rejected],
                              reject_reason=reason[rejected])
    good = df[reason == ""][COLUMNS]
    dup = good.duplicated(subset=["source", "series_id", "obs_date"], keep="last")
    if dup.any():
        bad = pd.concat([bad, good[dup].assign(reject_reason="duplicate_key")])
        good = good[~dup]
    return good.reset_index(drop=True), bad.reset_index(drop=True)
