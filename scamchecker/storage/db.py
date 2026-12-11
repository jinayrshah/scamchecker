"""Database models and the SQL-backed RegistryStore.

SQLite file locally and in tests; Turso (libSQL) in production via the sqlalchemy-libsql
dialect: DATABASE_URL=sqlite+libsql://<db>-<org>.turso.io?secure=true plus TURSO_AUTH_TOKEN.
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import Engine, func
from sqlmodel import Field, Session, SQLModel, create_engine, select

from scamchecker.core.lookups.base import LenderRecord, SebiRecord
from scamchecker.settings import get_settings


def _now() -> datetime:
    return datetime.now(UTC)


class SebiIntermediary(SQLModel, table=True):
    reg_no: str = Field(primary_key=True)
    name: str = Field(index=True)
    category: str = ""
    updated_at: datetime = Field(default_factory=_now)


class Lender(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    app_name: str = Field(default="", index=True)
    kind: str = "nbfc"
    updated_at: datetime = Field(default_factory=_now)


class BadUrl(SQLModel, table=True):
    key: str = Field(primary_key=True)  # full URL or bare host
    source: str = ""
    updated_at: datetime = Field(default_factory=_now)


class Report(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)  # upi, phone, url, host
    value: str = Field(index=True)
    reporter_hash: str = Field(index=True)  # salted hash of the Telegram user id
    created_at: datetime = Field(default_factory=_now)


class Check(SQLModel, table=True):
    """One check. Text is kept only if the user reports it or gives feedback."""

    id: str = Field(primary_key=True)
    user_hash: str = Field(index=True)
    text_hash: str = Field(index=True)
    text: str | None = None
    level: str = ""
    family: str = ""
    score: float = 0.0
    signal_ids: str = ""  # comma-separated
    llm_used: bool = False
    latency_ms: int = 0
    reported: bool = False
    created_at: datetime = Field(default_factory=_now)


class Feedback(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    check_id: str = Field(index=True)
    user_hash: str = Field(index=True)
    helpful: bool
    created_at: datetime = Field(default_factory=_now)


def normalize_db_url(url: str) -> str:
    """Accept the URL exactly as `turso db show --url` prints it (libsql://host)."""
    url = url.strip()
    for prefix in ("libsql://", "https://"):
        if url.startswith(prefix):
            url = "sqlite+libsql://" + url[len(prefix) :]
            if "secure=" not in url:
                url += ("&" if "?" in url else "?") + "secure=true"
    return url


def make_engine(url: str | None = None, auth_token: str | None = None) -> Engine:
    s = get_settings()
    url = normalize_db_url(url or s.database_url)
    token = auth_token if auth_token is not None else s.turso_auth_token
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite+libsql") and token:
        connect_args["auth_token"] = token
    if url.startswith("sqlite:"):
        connect_args["check_same_thread"] = False
    return create_engine(url, connect_args=connect_args)


@lru_cache(maxsize=1)
def default_engine() -> Engine:
    return make_engine()


def init_db(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)


class SqlRegistry:
    """RegistryStore backed by the database. Registry tables are cached in memory briefly."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def sebi_count(self) -> int:
        with Session(self.engine) as s:
            return int(s.exec(select(func.count()).select_from(SebiIntermediary)).one())

    def sebi_by_reg(self, reg_no: str) -> SebiRecord | None:
        with Session(self.engine) as s:
            row = s.get(SebiIntermediary, reg_no.upper())
            return SebiRecord(row.reg_no, row.name, row.category) if row else None

    def sebi_all(self) -> list[SebiRecord]:
        with Session(self.engine) as s:
            return [
                SebiRecord(r.reg_no, r.name, r.category) for r in s.exec(select(SebiIntermediary))
            ]

    def lender_count(self) -> int:
        with Session(self.engine) as s:
            return int(s.exec(select(func.count()).select_from(Lender)).one())

    def lenders_all(self) -> list[LenderRecord]:
        with Session(self.engine) as s:
            return [LenderRecord(r.name, r.app_name, r.kind) for r in s.exec(select(Lender))]

    def bad_url_source(self, url: str, host: str) -> str | None:
        with Session(self.engine) as s:
            row = s.get(BadUrl, url) or s.get(BadUrl, host)
            return row.source if row else None

    def report_count(self, kind: str, value: str) -> int:
        with Session(self.engine) as s:
            q = (
                select(func.count(func.distinct(Report.reporter_hash)))
                .where(Report.kind == kind)
                .where(Report.value == value)
            )
            return int(s.exec(q).one())
