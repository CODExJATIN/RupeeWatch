from finpipe.load.snowflake import setup_statements


def test_snowflake_setup_skips_create_database_when_it_exists():
    script = "CREATE DATABASE IF NOT EXISTS FINANCE;\nCREATE SCHEMA IF NOT EXISTS FINANCE.RAW;\n"
    assert setup_statements(script, database_exists=True) == ["CREATE SCHEMA IF NOT EXISTS FINANCE.RAW"]
    assert len(setup_statements(script, database_exists=False)) == 2
