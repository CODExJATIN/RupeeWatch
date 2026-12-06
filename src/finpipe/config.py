import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"


@dataclass(frozen=True)
class Settings:
    raw_dir: Path = Path(os.getenv("RAW_DIR", "data/raw"))
    staging_dir: Path = Path(os.getenv("STAGING_DIR", "data/clean"))
    fx_base: str = os.getenv("FX_BASE", "EUR")
    fx_symbols: str = os.getenv("FX_SYMBOLS", "USD,GBP,INR,JPY")
    fred_series: str = os.getenv("FRED_SERIES", "DGS10,DEXINUS")
    excel_url: str = os.getenv("EXCEL_URL", "")
    excel_sheet: str = os.getenv("EXCEL_SHEET", "all")
    excel_date_col: str = os.getenv("EXCEL_DATE_COL", "1")
    excel_value_col: str = os.getenv("EXCEL_VALUE_COL", "3")
    excel_series_id: str = os.getenv("EXCEL_SERIES_ID", "REPO_RATE")
    excel_header_row: int = int(os.getenv("EXCEL_HEADER_ROW", "5"))
    excel_dayfirst: bool = os.getenv("EXCEL_DAYFIRST", "true").lower() == "true"


def azure_url() -> str:
    from urllib.parse import quote_plus

    odbc = (
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{os.environ['AZURE_SQL_SERVER']},1433;"
        f"Database={os.environ['AZURE_SQL_DATABASE']};"
        f"Uid={os.environ['AZURE_SQL_USER']};Pwd={os.environ['AZURE_SQL_PASSWORD']};"
        "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
    )
    return "mssql+pyodbc:///?odbc_connect=" + quote_plus(odbc)


def snowflake_params() -> dict:
    keys = ["account", "user", "password", "warehouse", "database", "role"]
    params = {k: os.environ[f"SNOWFLAKE_{k.upper()}"] for k in keys if os.getenv(f"SNOWFLAKE_{k.upper()}")}
    key_file = os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE")
    if key_file:
        params["private_key_file"] = os.path.expanduser(key_file)
        params["authenticator"] = "SNOWFLAKE_JWT"
        params.pop("password", None)
    return params
