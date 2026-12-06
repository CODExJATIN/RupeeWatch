import json

import pandas as pd

from finpipe import extract
from finpipe.transform import clean


def test_parse_fx_json(tmp_path):
    p = tmp_path / "fx.json"
    p.write_text(json.dumps({"base": "EUR", "rates": {
        "2026-11-02": {"USD": 1.08, "INR": 90.1}, "2026-11-03": {"USD": 1.09, "INR": 90.4}}}))
    df = extract.parse_fx(p)
    assert len(df) == 4
    assert set(df.series_id) == {"EURUSD", "EURINR"}


def test_parse_fred_csv_keeps_missing_marker(tmp_path):
    p = tmp_path / "DGS10.csv"
    p.write_text("observation_date,DGS10\n2026-11-02,4.21\n2026-11-03,.\n")
    df = extract.parse_fred(p)
    assert list(df.series_id.unique()) == ["DGS10"]
    assert df.value.tolist() == ["4.21", "."]


def test_parse_excel(tmp_path):
    p = tmp_path / "rates.xlsx"
    pd.DataFrame({"Date": ["2026-11-02", "2026-11-03"], "Value": [6.5, 6.25]}).to_excel(p, index=False)
    df = extract.parse_excel(p, "0", "Date", "Value", "repo_rate")
    assert df.value.tolist() == [6.5, 6.25]


def test_clean_rejects_with_reasons():
    raw = pd.DataFrame({
        "source": ["fred", "fred", "fred", "fred", "fred", "fred"],
        "series_id": ["dgs10"] * 6,
        "obs_date": ["2026-11-02", "bad", "2026-11-04", "2026-11-05", "2999-01-01", "2026-11-02"],
        "value": ["4.2", "4.3", ".", "-1", "4.0", "4.25"],
    })
    good, bad = clean(raw)
    assert len(good) == 1 and good.value.iloc[0] == 4.25
    assert good.series_id.iloc[0] == "DGS10"
    assert sorted(bad.reject_reason) == sorted([
        "invalid_date", "missing_or_non_numeric_value", "non_positive_value", "future_date", "duplicate_key"])


def test_clean_is_idempotent():
    raw = pd.DataFrame({"source": ["x"], "series_id": ["A"], "obs_date": ["2026-01-01"], "value": [1]})
    g1, _ = clean(raw)
    g2, b2 = clean(g1)
    assert g1.equals(g2) and b2.empty


def test_parse_excel_rbi_style(tmp_path):
    p = tmp_path / "rbi.xlsx"
    pd.DataFrame({
        "Effective Date": ["05-04-2016", "09-07-2016", "04-10-2016", "Source: RBI"],
        "Bank Rate": [7.00, "-", 6.75, None],
        "Repo": [6.50, "-", 6.25, None],
    }).to_excel(p, index=False)
    raw = extract.parse_excel(p, "0", "0", "2", "REPO_RATE", dayfirst=True)
    good, bad = clean(raw)
    assert [str(d) for d in good.obs_date] == ["2016-04-05", "2016-10-04"]  # 5 April, not 4 May
    assert good.value.tolist() == [6.50, 6.25]
    assert sorted(bad.reject_reason) == ["invalid_date", "missing_or_non_numeric_value"]


def test_fetch_excel_local_file(tmp_path):
    src = tmp_path / "rates.xlsx"
    src.write_bytes(b"x")
    landed = extract.fetch_excel(tmp_path / "raw", str(src))
    assert landed.read_bytes() == b"x" and landed.parent.parent.name == "excel"


def test_parse_excel_real_date_cells_are_not_day_swapped(tmp_path):
    import datetime as dt

    p = tmp_path / "rbi.xlsx"
    pd.DataFrame({"Effective Date": [dt.datetime(2025, 12, 5), "06-06-2025"],
                  "Repo": [5.25, 5.50]}).to_excel(p, index=False)
    df = extract.parse_excel(p, "0", "0", "1", "REPO_RATE", dayfirst=True)
    assert df.obs_date.tolist() == ["2025-12-05", "2025-06-06"]


def test_parse_excel_all_sheets(tmp_path):
    p = tmp_path / "rbi.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame({"Date": ["2016-10-04"], "Repo": [6.25]}).to_excel(w, sheet_name="T_40(i)", index=False)
        pd.DataFrame({"Date": ["2025-12-05"], "Repo": [5.25]}).to_excel(w, sheet_name="T_40(ii)", index=False)
    df = extract.parse_excel(p, "all", "0", "1", "REPO_RATE")
    assert df.obs_date.tolist() == ["2016-10-04", "2025-12-05"]
    assert df.value.tolist() == [6.25, 5.25]


def test_clean_rejects_batch_where_no_date_parses():
    raw = pd.DataFrame({"source": ["excel"] * 2, "series_id": ["REPO_RATE"] * 2,
                        "obs_date": ["Notes", None], "value": ["6.5", "6.25"]})
    good, bad = clean(raw)
    assert good.empty and bad.reject_reason.tolist() == ["invalid_date", "invalid_date"]


def test_snowflake_setup_skips_create_database_when_it_exists():
    from finpipe.load.snowflake import setup_statements

    script = "CREATE DATABASE IF NOT EXISTS FINANCE;\nCREATE SCHEMA IF NOT EXISTS FINANCE.RAW;\n"
    assert setup_statements(script, database_exists=True) == ["CREATE SCHEMA IF NOT EXISTS FINANCE.RAW"]
    assert len(setup_statements(script, database_exists=False)) == 2


def test_rejected_rows_keep_the_original_text():
    raw = pd.DataFrame({"source": ["excel", "excel", "fred"], "series_id": ["REPO_RATE"] * 2 + ["DGS10"],
                        "obs_date": ["Notes : 1. - : Indicates no change.", "2025-11-29", "1962-02-12"],
                        "value": [None, "-", None]})
    good, bad = clean(raw)
    assert good.empty
    assert bad.obs_date.tolist() == ["Notes : 1. - : Indicates no change.", "2025-11-29", "1962-02-12"]
    assert bad.value.tolist() == ["", "-", ""]
