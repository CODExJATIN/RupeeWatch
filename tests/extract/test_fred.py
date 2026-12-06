from finpipe.extract import parse_fred


def test_parse_fred_csv_keeps_missing_marker(tmp_path):
    p = tmp_path / "DGS10.csv"
    p.write_text("observation_date,DGS10\n2026-11-02,4.21\n2026-11-03,.\n")
    df = parse_fred(p)
    assert list(df.series_id.unique()) == ["DGS10"]
    assert df.value.tolist() == ["4.21", "."]
