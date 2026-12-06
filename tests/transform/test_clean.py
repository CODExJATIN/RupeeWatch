import pandas as pd

from finpipe.transform import clean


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


def test_clean_rejects_batch_where_no_date_parses():
    raw = pd.DataFrame({"source": ["excel"] * 2, "series_id": ["REPO_RATE"] * 2,
                        "obs_date": ["Notes", None], "value": ["6.5", "6.25"]})
    good, bad = clean(raw)
    assert good.empty and bad.reject_reason.tolist() == ["invalid_date", "invalid_date"]


def test_rejected_rows_keep_the_original_text():
    raw = pd.DataFrame({"source": ["excel", "excel", "fred"], "series_id": ["REPO_RATE"] * 2 + ["DGS10"],
                        "obs_date": ["Notes : 1. - : Indicates no change.", "2025-11-29", "1962-02-12"],
                        "value": [None, "-", None]})
    good, bad = clean(raw)
    assert good.empty
    assert bad.obs_date.tolist() == ["Notes : 1. - : Indicates no change.", "2025-11-29", "1962-02-12"]
    assert bad.value.tolist() == ["", "-", ""]
