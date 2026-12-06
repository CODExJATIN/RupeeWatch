from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import requests

COLUMNS = ["source", "series_id", "obs_date", "value"]


def http_get(url: str, params: dict | None = None, retries: int = 3) -> requests.Response:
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


def land(raw_dir: Path, source: str, name: str, content: bytes) -> Path:
    folder = raw_dir / source / dt.date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    return path
