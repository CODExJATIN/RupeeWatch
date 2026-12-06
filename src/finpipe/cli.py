import argparse
import datetime as dt
import logging

import pandas as pd

from . import extract
from .config import Settings
from .transform import clean as clean_rows

log = logging.getLogger("finpipe")


def run_extract_and_clean(s: Settings, days: int) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    frames = []

    p = extract.fetch_fx(s.raw_dir, s.fx_base, s.fx_symbols, start.isoformat(), end.isoformat())
    frames.append(extract.parse_fx(p))
    for sid in filter(None, s.fred_series.split(",")):
        frames.append(extract.parse_fred(extract.fetch_fred(s.raw_dir, sid.strip())))
    if s.excel_url:
        p = extract.fetch_excel(s.raw_dir, s.excel_url)
        frames.append(extract.parse_excel(p, s.excel_sheet, s.excel_date_col, s.excel_value_col,
                                          s.excel_series_id, s.excel_header_row,
                                          s.excel_dayfirst))
    else:
        log.warning("EXCEL_URL not set; skipping Excel source (RBI repo rate). GOLD.RBI_DECISION_IMPACT will be empty")

    raw = pd.concat(frames, ignore_index=True)
    good, bad = clean_rows(raw)
    log.info("read=%d good=%d rejected=%d", len(raw), len(good), len(bad))
    return good, bad, len(raw)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("snowflake.connector").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser(prog="finpipe")
    ap.add_argument("command",
                    choices=["init-db", "extract-clean", "run-all", "migrate-snowflake", "check", "report"])
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    s = Settings()

    if a.command == "init-db":
        from .load import azure as load_azure, snowflake as load_snowflake
        load_azure.init_schema()
        load_snowflake.init_schema()
    elif a.command == "extract-clean":
        good, bad, _ = run_extract_and_clean(s, a.days)
        s.staging_dir.mkdir(parents=True, exist_ok=True)
        good.to_parquet(s.staging_dir / "good.parquet")
        bad.to_csv(s.staging_dir / "rejected.csv", index=False)
    elif a.command == "run-all":
        from .load import azure as load_azure, reconcile, snowflake as load_snowflake
        good, bad, n = run_extract_and_clean(s, a.days)
        run_id = load_azure.load(good, bad, n)
        log.info("azure run %s done; migrated %d rows to snowflake", run_id, load_snowflake.migrate())
        result = reconcile.reconcile()
        (log.info if (result.status == "ok").all() else log.warning)(reconcile.summary(result))
    elif a.command == "migrate-snowflake":
        from .load import snowflake as load_snowflake
        log.info("migrated %d rows", load_snowflake.migrate())
    elif a.command == "check":
        from .load import reconcile
        result = reconcile.reconcile()
        print(result.to_string(index=False))
        print(reconcile.summary(result))
        if (result.status != "ok").any():
            raise SystemExit(1)
    elif a.command == "report":
        from .load import snowflake as load_snowflake
        pd.set_option("display.width", 200, "display.max_columns", 20)
        for title, df in load_snowflake.report().items():
            print(f"\n=== {title} ===")
            print(df.to_string(index=False) if len(df) else "(no data yet)")


if __name__ == "__main__":
    main()
