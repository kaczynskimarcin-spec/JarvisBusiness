from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import Settings


def build_engine(settings: Settings):
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": 5, "options": "-c statement_timeout=10000"},
        hide_parameters=True,
    )


def session_factory(engine):
    return sessionmaker(engine, expire_on_commit=False)


def check_ready(engine) -> None:
    with engine.connect() as conn:
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        if revision != "0006":
            raise RuntimeError("Database migration required")
        conn.execute(text("SELECT id FROM jobs LIMIT 0"))
