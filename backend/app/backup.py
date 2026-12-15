"""Run from backend: python -m app.backup {create,restore} BACKUP_PATH."""

import argparse
import os
from pathlib import Path

from app.db import make_engine


def copy_database(source: Path, target: Path, key: str, *, restore: bool = False) -> None:
    """Create a new encrypted file. Refuse to replace an existing database."""
    if not source.is_file() or source.stat().st_size == 0:
        raise FileNotFoundError("Нет исходной базы данных.")
    engine = make_engine(source, key)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.touch(mode=0o600, exist_ok=False)
    try:
        try:
            with engine.connect() as conn:
                conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                conn.exec_driver_sql(
                    "ATTACH DATABASE ? AS snapshot KEY ?", (str(target), f"x'{key}'")
                )
                conn.exec_driver_sql("SELECT sqlcipher_export('snapshot')").scalar()
                conn.exec_driver_sql("DETACH DATABASE snapshot")
        finally:
            engine.dispose()

        # Reopen independently. Neither a plaintext export nor a wrong key passes.
        check = make_engine(target, key)
        try:
            with check.begin() as conn:
                if restore:
                    conn.exec_driver_sql("DELETE FROM sessions")
                if (
                    conn.connection.driver_connection.execute(
                        "PRAGMA cipher_integrity_check"
                    ).fetchone()
                    or conn.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok"
                    or conn.exec_driver_sql("PRAGMA foreign_key_check").first()
                ):
                    raise RuntimeError("Нарушена целостность копии.")
        finally:
            check.dispose()
    except Exception:
        target.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Зашифрованные резервные копии КриптоЛаб")
    parser.add_argument("action", choices=("create", "restore"))
    parser.add_argument("backup_path", type=Path)
    args = parser.parse_args()
    database = Path(os.getenv("DB_PATH", "data/cryptolab.db"))
    key = os.getenv("DB_KEY", "")
    if args.action == "create":
        copy_database(database, args.backup_path, key)
    else:
        copy_database(args.backup_path, database, key, restore=True)
    print("Копирование и проверка целостности завершены.")


if __name__ == "__main__":
    main()
