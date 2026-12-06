from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .common import COLUMNS, http_get, land

FX_URL = "https://api.frankfurter.dev/v1/{start}..{end}"


def fetch_fx(raw_dir: Path, base: str, symbols: str, start: str, end: str) -> Path:
    r = http_get(FX_URL.format(start=start, end=end), {"base": base, "symbols": symbols})
    return land(raw_dir, "fx_json", f"{base}_{start}_{end}.json", r.content)


def parse_fx(path: Path) -> pd.DataFrame:
    payload = json.loads(Path(path).read_text())
    base = payload["base"]
    rows = [
        ("frankfurter", f"{base}{ccy}", day, rate)
        for day, rates in payload["rates"].items()
        for ccy, rate in rates.items()
    ]
    return pd.DataFrame(rows, columns=COLUMNS)
