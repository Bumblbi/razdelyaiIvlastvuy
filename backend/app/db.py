"""SQLCipher is the only supported DB-API driver. All timestamps are UTC."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    JSON,
    Engine,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import QueuePool
from sqlcipher3 import dbapi2 as sqlcipher


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__: ClassVar = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30, collation="NOCASE"), unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    consent_version: Mapped[str]
    consent_at: Mapped[datetime] = mapped_column(default=utcnow)


class SessionToken(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Analysis(Base):
    __tablename__ = "analysis_history"
    __table_args__ = (
        Index("ix_history_user_date", "user_id", "created_at"),
        Index(
            "uq_history_active",
            "user_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'running')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    algorithm: Mapped[str] = mapped_column(default="AES-128")
    mode: Mapped[str]
    rounds: Mapped[int]
    groups: Mapped[int]
    ciphertext: Mapped[str | None]
    plaintext: Mapped[str | None]
    unknown_bits: Mapped[int | None]
    parameters_json: Mapped[dict] = mapped_column(JSON)
    result_json: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    execution_time_ms: Mapped[float | None]
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    completed_at: Mapped[datetime | None]


class Step(Base):
    __tablename__ = "analysis_steps"
    __table_args__ = (UniqueConstraint("analysis_id", "step_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analysis_history.id", ondelete="CASCADE"))
    step_number: Mapped[int]
    title: Mapped[str]
    description: Mapped[str]
    formula: Mapped[str | None]
    result_json: Mapped[dict | str | None] = mapped_column(JSON(none_as_null=True))


def make_engine(path: Path, key: str) -> Engine:
    if not key or not re.fullmatch(r"[a-fA-F0-9]{64}", key):
        raise RuntimeError("DB_KEY должен содержать 64 шестнадцатеричных символа.")
    path = Path(path).absolute()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600)
    if os.name == "posix":
        path.chmod(0o600)

    def connect():
        conn = sqlcipher.connect(str(path), timeout=10, check_same_thread=False)
        try:
            # PRAGMA does not accept bind parameters. The raw key is strictly hex
            # and never goes through the SQLAlchemy URL or SQL logging.
            conn.execute(f"""PRAGMA key = "x'{key}'" """)
            if not conn.execute("PRAGMA cipher_version").fetchone():
                raise RuntimeError("SQLCipher недоступен.")
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("PRAGMA journal_mode=DELETE").fetchone()
            return conn
        except Exception:
            conn.close()
            raise

    return create_engine(
        "sqlite+pysqlite://",
        module=sqlcipher,
        creator=connect,
        poolclass=QueuePool,
        hide_parameters=True,
    )


def migrate(engine: Engine) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["engine"] = engine
    command.upgrade(config, "head")
