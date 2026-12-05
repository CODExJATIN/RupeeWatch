from __future__ import annotations

import datetime as dt
import io
import time
from pathlib import Path

import pandas as pd
import requests

COLUMNS = ["source", "series_id", "obs_date", "value"]
FX_URL = "https://api.frankfurter.dev/v1/{start}..{end}"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def _get(url: str, params: dict | None = None, retries: int = 3) -> requests.Response:
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"{r.status_code} from {url}")
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def _land(raw_dir: Path, source: str, name: str, content: bytes) -> Path:
    folder = raw_dir / source / dt.date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    return path


def fetch_fx(raw_dir: Path, base: str, symbols: str, start: str, end: str) -> Path:
    r = _get(FX_URL.format(start=start, end=end), {"base": base, "symbols": symbols})
    return _land(raw_dir, "fx_json", f"{base}_{start}_{end}.json", r.content)


def parse_fx(path: Path) -> pd.DataFrame:
    import json

    payload = json.loads(Path(path).read_text())
    base = payload["base"]
    rows = [
        ("frankfurter", f"{base}{ccy}", day, rate)
        for day, rates in payload["rates"].items()
        for ccy, rate in rates.items()
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


def fetch_fred(raw_dir: Path, series_id: str) -> Path:
    r = _get(FRED_URL, {"id": series_id})
    return _land(raw_dir, "fred_csv", f"{series_id}.csv", r.content)


def parse_fred(path: Path) -> pd.DataFrame:
    path = Path(path)
    series_id = path.stem
    df = pd.read_csv(path, dtype=str)
    date_col, value_col = df.columns[0], df.columns[1]
    out = pd.DataFrame(
        {"source": "fred", "series_id": series_id, "obs_date": df[date_col], "value": df[value_col]}
    )
    return out[COLUMNS]


def fetch_excel(raw_dir: Path, url_or_path: str) -> Path:
    local = Path(url_or_path.removeprefix("file://")).expanduser()
    if not url_or_path.startswith(("http://", "https://")):
        if not local.exists():
            raise FileNotFoundError(f"Excel source not found: {local}")
        return _land(raw_dir, "excel", local.name, local.read_bytes())
    r = _get(url_or_path)
    return _land(raw_dir, "excel", Path(url_or_path.split("?")[0]).name or "download.xlsx", r.content)


def _pick(df: pd.DataFrame, col: str) -> pd.Series:
    return df.iloc[:, int(col)] if str(col).isdigit() else df[col]


def parse_excel(path: Path, sheet: str | int, date_col: str, value_col: str,
                series_id: str, header_row: int = 0, dayfirst: bool = False) -> pd.DataFrame:
    sheet = int(sheet) if str(sheet).isdigit() else sheet
    df = pd.read_excel(path, sheet_name=sheet, header=header_row, dtype=object)
    df.columns = [str(c).strip() for c in df.columns]
    raw_dates = _pick(df, date_col)
    parsed = pd.to_datetime(raw_dates.astype(str), format="mixed", dayfirst=dayfirst, errors="coerce")
    obs_date = parsed.dt.strftime("%Y-%m-%d").where(parsed.notna(), raw_dates.astype(str))
    out = pd.DataFrame(
        {"source": "excel", "series_id": series_id, "obs_date": obs_date, "value": _pick(df, value_col)}
    )
    return out[COLUMNS]
