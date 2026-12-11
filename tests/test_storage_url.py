from scamchecker.storage.db import normalize_db_url


def test_turso_cli_url_is_normalized() -> None:
    assert (
        normalize_db_url(" libsql://scamchecker-x.turso.io ")
        == "sqlite+libsql://scamchecker-x.turso.io?secure=true"
    )


def test_sqlalchemy_url_is_unchanged() -> None:
    url = "sqlite+libsql://h.turso.io?secure=true"
    assert normalize_db_url(url) == url
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"
