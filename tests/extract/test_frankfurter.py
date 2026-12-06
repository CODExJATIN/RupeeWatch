import json

from finpipe.extract import parse_fx


def test_parse_fx_json(tmp_path):
    p = tmp_path / "fx.json"
    p.write_text(json.dumps({"base": "EUR", "rates": {
        "2026-11-02": {"USD": 1.08, "INR": 90.1}, "2026-11-03": {"USD": 1.09, "INR": 90.4}}}))
    df = parse_fx(p)
    assert len(df) == 4
    assert set(df.series_id) == {"EURUSD", "EURINR"}
