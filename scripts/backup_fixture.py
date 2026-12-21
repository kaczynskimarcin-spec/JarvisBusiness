"""Synthetic backup/restore fixture; refuses every database except isolated drill names."""

import hashlib
import json
import re

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.bootstrap import seed
from app.config import get_settings
from app.db import build_engine, session_factory
from app.models import Base
from app.queue import claim_job, enqueue, finish_job
from app.schemas import JobCreate


def main():
    import sys

    settings = get_settings()
    database = make_url(settings.database_url.get_secret_value()).database
    if not re.fullmatch(r"jarvis_(backup|restore)_drill_[a-f0-9]{8}", database or ""):
        raise SystemExit("Refusing non-drill database")
    engine = build_engine(settings)
    factory = session_factory(engine)
    try:
        if "--seed" in sys.argv:
            command.upgrade(Config("alembic.ini"), "head")
            with factory.begin() as s:
                seed(s)
                enqueue(s, JobCreate(payload={"text": "backup-sentinel"}), "backup-fixture")
            claim = claim_job(factory, "backup-fixture", settings=settings)
            finish_job(
                factory,
                claim,
                {"status": "succeeded", "result": {"sentinel": "preserved"}, "usage": {}},
            )
        rows = {}
        with engine.connect() as conn:
            for name, table in sorted(Base.metadata.tables.items()):
                rows[name] = [
                    dict(row)
                    for row in conn.execute(
                        select(table).order_by(*table.primary_key.columns)
                    ).mappings()
                ]
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()
        print(
            json.dumps(
                {"digest": digest, "counts": {key: len(value) for key, value in rows.items()}}
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
