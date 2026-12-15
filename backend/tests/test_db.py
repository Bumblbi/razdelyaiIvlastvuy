import os
import secrets
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DatabaseError, IntegrityError
from sqlalchemy.orm import Session

from app.backup import copy_database
from app.db import Analysis, SessionToken, Step, User, make_engine, migrate, utcnow


def account(username="CipherDemoLogin"):
    return User(username=username, password_hash="dummy", consent_version="test")


@pytest.fixture
def encrypted(tmp_path):
    path = tmp_path / "data" / "test.db"
    key = secrets.token_hex(32)
    engine = make_engine(path, key)
    try:
        migrate(engine)
        with Session(engine) as db, db.begin():
            db.add(account())
            db.flush()
            db.add(SessionToken(user_id=1, token_hash="dummy", expires_at=utcnow()))
        yield path, key, engine
    finally:
        engine.dispose()


@pytest.mark.parametrize("key", ["", "a" * 63, "g" * 64])
def test_missing_or_malformed_key_fails_before_creating_database(tmp_path, key):
    path = tmp_path / "test.db"
    with pytest.raises(RuntimeError, match="DB_KEY"):
        make_engine(path, key)
    assert not path.exists()


def test_encryption_and_restart(encrypted):
    path, _, engine = encrypted
    engine.dispose()
    with (
        closing(sqlite3.connect(path)) as unencrypted,
        pytest.raises(sqlite3.DatabaseError),
    ):
        unencrypted.execute("SELECT count(*) FROM sqlite_master")
    wrong = make_engine(path, secrets.token_hex(32))
    try:
        with pytest.raises(DatabaseError):
            migrate(wrong)
    finally:
        wrong.dispose()

    migrate(engine)
    with Session(engine) as db:
        assert db.get(User, 1).username == "CipherDemoLogin"
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0


def test_settings_and_journal(encrypted):
    path, _, engine = encrypted
    with engine.connect() as first, engine.connect() as second:
        for conn in (first, second):
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert conn.exec_driver_sql("PRAGMA temp_store").scalar() == 2
            assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "delete"
        first.exec_driver_sql("UPDATE users SET username='changed'")
        journal = path.with_name(path.name + "-journal")
        assert b"CipherDemoLogin" not in journal.read_bytes()
        assert b"CipherDemoLogin" not in path.read_bytes()
    assert not journal.exists()


def test_encrypted_restore_invalidates_sessions(encrypted, tmp_path):
    path, key, engine = encrypted
    engine.dispose()
    backup = tmp_path / "snapshot.db"
    restored = tmp_path / "restored.db"
    copy_database(path, backup, key)
    with pytest.raises(FileExistsError):
        copy_database(path, backup, key)
    with (
        closing(sqlite3.connect(backup)) as plain,
        pytest.raises(sqlite3.DatabaseError),
    ):
        plain.execute("SELECT * FROM users")
    copy_database(backup, restored, key, restore=True)
    other = make_engine(restored, key)
    try:
        migrate(other)
        with Session(other) as db:
            assert db.get(User, 1).username == "CipherDemoLogin"
            assert db.scalar(select(SessionToken)) is None
    finally:
        other.dispose()


def test_constraints_and_cascades(encrypted):
    _, _, engine = encrypted
    task = {"user_id": 1, "mode": "practical", "rounds": 4, "groups": 2, "parameters_json": {}}
    with Session(engine) as db:
        with pytest.raises(IntegrityError), db.begin():
            db.add(account("cipherdemologin"))
        with db.begin():
            db.add(Analysis(**task, id="first", status="running"))
            db.flush()
            db.add(Step(analysis_id="first", step_number=1, title="Шаг", description="Текст"))
        with pytest.raises(IntegrityError), db.begin():
            db.add(Analysis(**task, status="pending"))
        with pytest.raises(IntegrityError), db.begin():
            db.add(Step(analysis_id="first", step_number=1, title="Шаг", description="Текст"))
        with db.begin():
            db.delete(db.get(User, 1))
        for model in (SessionToken, Analysis, Step):
            assert db.scalar(select(model)) is None
        replacement = account()
        db.add(replacement)
        db.flush()
        assert replacement.id > 1
