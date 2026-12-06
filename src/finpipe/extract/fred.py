from __future__ import annotations

from pathlib import Path

import pandas as pd

from .common import COLUMNS, http_get, land

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def fetch_fred(raw_dir: Path, series_id: str) -> Path:
    r = http_get(FRED_URL, {"id": series_id})
    return land(raw_dir, "fred_csv", f"{series_id}.csv", r.content)


def parse_fred(path: Path) -> pd.DataFrame:
    path = Path(path)
    series_id = path.stem
    df = pd.read_csv(path, dtype=str)
    date_col, value_col = df.columns[0], df.columns[1]
    out = pd.DataFrame(
        {"source": "fred", "series_id": series_id, "obs_date": df[date_col], "value": df[value_col]}
    )
    return out[COLUMNS]
