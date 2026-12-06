from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .common import COLUMNS, http_get, land


def fetch_excel(raw_dir: Path, url_or_path: str) -> Path:
    local = Path(url_or_path.removeprefix("file://")).expanduser()
    if not url_or_path.startswith(("http://", "https://")):
        if not local.exists():
            raise FileNotFoundError(f"Excel source not found: {local}")
        return land(raw_dir, "excel", local.name, local.read_bytes())
    r = http_get(url_or_path)
    return land(raw_dir, "excel", Path(url_or_path.split("?")[0]).name or "download.xlsx", r.content)


def _pick(df: pd.DataFrame, col: str) -> pd.Series:
    return df.iloc[:, int(col)] if str(col).isdigit() else df[col]


def _excel_dates_to_iso(raw: pd.Series, dayfirst: bool) -> pd.Series:
    is_date = raw.map(lambda v: isinstance(v, dt.date))
    parsed = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    if is_date.any():
        parsed[is_date] = pd.to_datetime(raw[is_date].tolist())
    text = ~is_date & raw.notna()
    if text.any():
        parsed[text] = pd.to_datetime(raw[text].astype(str), format="mixed", dayfirst=dayfirst,
                                      errors="coerce")
    return parsed.dt.strftime("%Y-%m-%d").where(parsed.notna(), raw.astype(str))


def parse_excel(path: Path, sheet: str | int, date_col: str, value_col: str,
                series_id: str, header_row: int = 0, dayfirst: bool = False) -> pd.DataFrame:
    if str(sheet).lower() == "all":
        sheet_name = None
    else:
        sheet_name = int(sheet) if str(sheet).isdigit() else sheet
    read = pd.read_excel(path, sheet_name=sheet_name, header=header_row, dtype=object)
    frames = list(read.values()) if isinstance(read, dict) else [read]
    out = []
    for df in frames:
        df.columns = [str(c).strip() for c in df.columns]
        out.append(pd.DataFrame({
            "source": "excel",
            "series_id": series_id,
            "obs_date": _excel_dates_to_iso(_pick(df, date_col), dayfirst),
            "value": _pick(df, value_col),
        }))
    return pd.concat(out, ignore_index=True)[COLUMNS]
