from __future__ import annotations

import atexit
import functools
import logging
import time
import uuid
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from .config import azure_url

SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "azure"
log = logging.getLogger("finpipe")


def retry(fn, attempts: int = 8, delay: float = 15.0, sleep=time.sleep):
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except OperationalError:
            if attempt == attempts:
                raise
            log.warning("Azure SQL not reachable (attempt %d/%d), probably resuming from pause; "
                        "retrying in %.0fs", attempt, attempts, delay)
            sleep(delay)
    raise RuntimeError("unreachable")


def _ping(eng) -> None:
    with eng.connect() as c:
        c.execute(text("SELECT 1"))


@functools.cache
def engine():
    eng = create_engine(azure_url(), fast_executemany=True)
    atexit.register(eng.dispose)
    retry(lambda: _ping(eng))
    return eng


def init_schema() -> None:
    with engine().begin() as c:
        for stmt in (SQL_DIR / "001_schema.sql").read_text().split("\nGO\n"):
            if stmt.strip():
                c.execute(text(stmt))


def load(good: pd.DataFrame, rejected: pd.DataFrame, rows_read: int) -> str:
    run_id = str(uuid.uuid4())
    eng = engine()
    with eng.begin() as c:
        c.execute(text("INSERT INTO ops.etl_run_log(run_id,status,rows_read) VALUES (:r,'running',:n)"),
                  {"r": run_id, "n": rows_read})
    try:
        with eng.begin() as c:
            c.execute(text("TRUNCATE TABLE stg.market_observations"))
            good.assign(run_id=run_id).to_sql(
                "market_observations", c, schema="stg", if_exists="append", index=False, chunksize=1000)
            if len(rejected):
                rejected.assign(  # original text, capped at the column size (NVARCHAR(4000))
                    run_id=run_id,
                    obs_date=rejected["obs_date"].astype(str).str.slice(0, 4000),
                    value=rejected["value"].astype(str).str.slice(0, 4000),
                ).to_sql(
                    "rejected_rows", c, schema="ops", if_exists="append", index=False, chunksize=1000)
            c.execute(text((SQL_DIR / "002_merge.sql").read_text()))
            c.execute(text("UPDATE ops.etl_run_log SET status='success', rows_loaded=:g, rows_rejected=:b, "
                           "finished_at=SYSUTCDATETIME() WHERE run_id=:r"),
                      {"g": len(good), "b": len(rejected), "r": run_id})
    except Exception as exc:
        with eng.begin() as c:
            c.execute(text("UPDATE ops.etl_run_log SET status='failed', error=:e, finished_at=SYSUTCDATETIME() "
                           "WHERE run_id=:r"), {"e": str(exc)[:2000], "r": run_id})
        raise
    return run_id
