import pandas as pd

from finpipe.load.reconcile import compare_counts, summary


def test_counts_match():
    azure = pd.DataFrame({"source": ["fred", "excel"], "series_id": ["DGS10", "REPO_RATE"], "n": [16215, 56]})
    sf = pd.DataFrame({"SOURCE": ["excel", "fred"], "SERIES_ID": ["REPO_RATE", "DGS10"], "N": [56, 16215]})
    result = compare_counts(azure, sf)
    assert result.status.tolist() == ["ok", "ok"]
    assert summary(result).startswith("row counts match: 16,271 rows")


def test_mismatch_and_series_missing_on_one_side():
    azure = pd.DataFrame({"source": ["fred", "fred"], "series_id": ["DGS10", "DEXINUS"], "n": [100, 50]})
    sf = pd.DataFrame({"source": ["fred"], "series_id": ["DGS10"], "n": [99]})
    result = compare_counts(azure, sf).set_index("series_id")
    assert result.loc["DGS10", "difference"] == 1
    assert result.loc["DEXINUS", "snowflake_rows"] == 0
    assert (result.status == "mismatch").all()
    assert "fred/DEXINUS (Azure 50, Snowflake 0)" in summary(result.reset_index())
