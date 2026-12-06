from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")
sqlglot = pytest.importorskip("sqlglot")

from finpipe.utils.sql import split_sql  # noqa: E402

GOLD_SQL = Path(__file__).resolve().parents[1] / "sql" / "snowflake" / "002_gold.sql"


@pytest.fixture()
def db():
    con = duckdb.connect()
    con.execute("ATTACH ':memory:' AS finance")
    con.execute("CREATE SCHEMA finance.clean")
    con.execute("""CREATE TABLE finance.clean.market_observations
                   (source VARCHAR, series_id VARCHAR, obs_date DATE, value DECIMAL(18,6), updated_at TIMESTAMP)""")
    rows = []
    for i in range(10):
        d = f"2026-11-{i + 2:02d}"
        rows += [("fred", "DEXINUS", d, 83.0 + 0.1 * i), ("fred", "DGS10", d, 4.0 + 0.01 * i),
                 ("frankfurter", "EURINR", d, 90.0 + 0.1 * i)]
    rows += [("excel", "REPO_RATE", "2026-10-01", 5.50), ("excel", "REPO_RATE", "2026-11-06", 5.25)]
    con.executemany("INSERT INTO finance.clean.market_observations VALUES (?, ?, ?, ?, now())", rows)
    for stmt in split_sql(GOLD_SQL.read_text()):
        con.execute(sqlglot.transpile(stmt, read="snowflake", write="duckdb")[0])
    return con


def q(con, sql):
    cur = con.execute(sql)
    cols = [c[0].lower() for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_inr_daily(db):
    rows = q(db, "SELECT * FROM finance.gold.inr_daily ORDER BY obs_date")
    assert len(rows) == 10
    assert rows[0]["usd_inr_1d_change_pct"] is None
    assert float(rows[1]["usd_inr_1d_change_pct"]) == pytest.approx(0.12, abs=0.001)
    assert rows[-1]["rupee_vs_30d_avg"] == "weaker than 30d avg"
    by_date = {str(r["obs_date"]): float(r["repo_rate"]) for r in rows}
    assert by_date["2026-11-05"] == 5.50 and by_date["2026-11-06"] == 5.25


def test_monthly_summary(db):
    [m] = q(db, "SELECT * FROM finance.gold.monthly_summary")
    assert m["trading_days"] == 10
    assert float(m["usd_inr_high"]) == pytest.approx(83.9)
    assert float(m["usd_inr_low"]) == pytest.approx(83.0)
    assert float(m["repo_rate_month_end"]) == 5.25


def test_rates_vs_rupee(db):
    rows = q(db, "SELECT * FROM finance.gold.rates_vs_rupee ORDER BY sort_order")
    assert [r["period"] for r in rows] == ["30 days", "90 days", "1 year", "5 years"]
    assert float(rows[0]["correlation_levels"]) == pytest.approx(1.0, abs=0.001)
    assert rows[0]["interpretation"].startswith("strong")


def test_rbi_decision_impact(db):
    [d] = q(db, "SELECT * FROM finance.gold.rbi_decision_impact")
    assert str(d["decision_date"]) == "2026-11-06"
    assert d["decision"] == "cut"
    assert float(d["change_pct_points"]) == pytest.approx(-0.25)
    assert d["rupee_reaction"] == "rupee weakened"
