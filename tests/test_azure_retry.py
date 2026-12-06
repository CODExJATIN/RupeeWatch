import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from finpipe.load_azure import retry


def _paused():
    return OperationalError("SELECT 1", {}, Exception("HYT00 Login timeout expired"))


def test_retry_waits_while_the_database_resumes():
    calls, sleeps = [], []

    def connect():
        calls.append(1)
        if len(calls) < 3:
            raise _paused()
        return "connected"

    assert retry(connect, attempts=5, delay=15, sleep=sleeps.append) == "connected"
    assert len(calls) == 3 and sleeps == [15, 15]


def test_retry_gives_up_after_the_last_attempt():
    def connect():
        raise _paused()

    with pytest.raises(OperationalError):
        retry(connect, attempts=3, delay=0, sleep=lambda s: None)


def test_retry_does_not_retry_other_errors():
    calls = []

    def bad_sql():
        calls.append(1)
        raise ProgrammingError("SELEC 1", {}, Exception("syntax"))

    with pytest.raises(ProgrammingError):
        retry(bad_sql, attempts=5, delay=0, sleep=lambda s: None)
    assert len(calls) == 1
