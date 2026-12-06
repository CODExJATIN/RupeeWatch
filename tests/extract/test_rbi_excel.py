import datetime as dt

import pandas as pd

from finpipe.extract import fetch_excel, parse_excel
from finpipe.transform import clean


def test_parse_excel(tmp_path):
    p = tmp_path / "rates.xlsx"
    pd.DataFrame({"Date": ["2026-11-02", "2026-11-03"], "Value": [6.5, 6.25]}).to_excel(p, index=False)
    df = parse_excel(p, "0", "Date", "Value", "repo_rate")
    assert df.value.tolist() == [6.5, 6.25]


def test_parse_excel_rbi_style(tmp_path):
    p = tmp_path / "rbi.xlsx"
    pd.DataFrame({
        "Effective Date": ["05-04-2016", "09-07-2016", "04-10-2016", "Source: RBI"],
        "Bank Rate": [7.00, "-", 6.75, None],
        "Repo": [6.50, "-", 6.25, None],
    }).to_excel(p, index=False)
    raw = parse_excel(p, "0", "0", "2", "REPO_RATE", dayfirst=True)
    good, bad = clean(raw)
    assert [str(d) for d in good.obs_date] == ["2016-04-05", "2016-10-04"]  # 5 April, not 4 May
    assert good.value.tolist() == [6.50, 6.25]
    assert sorted(bad.reject_reason) == ["invalid_date", "missing_or_non_numeric_value"]


def test_parse_excel_real_date_cells_are_not_day_swapped(tmp_path):
    p = tmp_path / "rbi.xlsx"
    pd.DataFrame({"Effective Date": [dt.datetime(2025, 12, 5), "06-06-2025"],
                  "Repo": [5.25, 5.50]}).to_excel(p, index=False)
    df = parse_excel(p, "0", "0", "1", "REPO_RATE", dayfirst=True)
    assert df.obs_date.tolist() == ["2025-12-05", "2025-06-06"]


def test_parse_excel_all_sheets(tmp_path):
    p = tmp_path / "rbi.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame({"Date": ["2016-10-04"], "Repo": [6.25]}).to_excel(w, sheet_name="T_40(i)", index=False)
        pd.DataFrame({"Date": ["2025-12-05"], "Repo": [5.25]}).to_excel(w, sheet_name="T_40(ii)", index=False)
    df = parse_excel(p, "all", "0", "1", "REPO_RATE")
    assert df.obs_date.tolist() == ["2016-10-04", "2025-12-05"]
    assert df.value.tolist() == [6.25, 5.25]


def test_fetch_excel_local_file(tmp_path):
    src = tmp_path / "rates.xlsx"
    src.write_bytes(b"x")
    landed = fetch_excel(tmp_path / "raw", str(src))
    assert landed.read_bytes() == b"x" and landed.parent.parent.name == "excel"
