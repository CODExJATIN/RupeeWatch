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


WHOLE_NUMBER_COLS = ("days", "count", "rows", "trading_days", "rows_read", "rows_loaded", "rows_rejected",
                     "rows_migrated", "days_compared")
TWO_DP_COLS = ("usd_inr", "eur_inr", "us_10y_yield", "repo_rate", "new_repo_rate", "change_pct_points")


def number_format(col: str) -> str:
    c = col.lower()
    if c in WHOLE_NUMBER_COLS or c.startswith("rows_"):
        return "%d"
    if "correlation" in c or c.endswith("_pct"):
        return "%.3f"
    if any(c.startswith(p) for p in TWO_DP_COLS) or c.endswith("_avg"):
        return "%.2f"
    return "%.4f"


def raw_files(raw_dir) -> pd.DataFrame:
    from pathlib import Path

    rows = [
        {"source": p.parent.parent.name, "landed_on": p.parent.name, "file": p.name,
         "size_kb": round(p.stat().st_size / 1024, 1), "path": str(p)}
        for p in Path(raw_dir).glob("*/*/*") if p.is_file()
    ]
    cols = ["source", "landed_on", "file", "size_kb", "path"]
    df = pd.DataFrame(rows, columns=cols)
    return df.sort_values(["landed_on", "source", "file"], ascending=[False, True, True]).reset_index(drop=True)


def raw_preview(path, max_rows: int = 200) -> dict[str, pd.DataFrame]:
    import json
    from pathlib import Path

    path = Path(path)
    if path.suffix == ".json":
        payload = json.loads(path.read_text())
        df = pd.DataFrame.from_dict(payload["rates"], orient="index")
        df.index.name = "date"
        return {"rates": df.reset_index().tail(max_rows)}
    if path.suffix == ".csv":
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        return {"first rows": df.head(max_rows // 2), "last rows": df.tail(max_rows // 2)}
    if path.suffix in (".xlsx", ".xls"):
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object)
        return {name: s.astype(str).replace({"nan": "", "NaT": ""}).head(max_rows) for name, s in sheets.items()}
    return {}
