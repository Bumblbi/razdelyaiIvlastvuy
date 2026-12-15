import os
from pathlib import Path

from alembic import context

from app.db import Base, make_engine


def run_migrations() -> None:
    engine = context.config.attributes.get("engine")
    from_cli = engine is None
    if from_cli:
        engine = make_engine(
            Path(os.getenv("DB_PATH", "data/cryptolab.db")), os.getenv("DB_KEY", "")
        )
    try:
        with engine.begin() as conn:
            # The DB-API's default mode does not start a transaction for DDL.
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            context.configure(connection=conn, target_metadata=Base.metadata)
            context.run_migrations()
    finally:
        if from_cli:
            engine.dispose()


run_migrations()
