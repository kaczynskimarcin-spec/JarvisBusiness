"""Verify 0004/0005 on a restored DEV copy, exclusively on Compose test-db."""

import hashlib
import json
import re

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import build_engine
from app.models import Base

NEW_TABLES = {
    "team_tasks",
    "task_dependencies",
    "agent_messages",
    "task_conflicts",
    "shared_experiences",
}


def fingerprint(connection, tables):
    result = {}
    for name in sorted(tables):
        quoted = connection.dialect.identifier_preparer.quote(name)
        count, digest = connection.execute(
            text(
                "SELECT count(*), md5(coalesce(string_agg(digest, '' ORDER BY digest), '')) "
                f"FROM (SELECT md5(row_to_json(t)::text) AS digest FROM {quoted} AS t) AS rows"
            )
        ).one()
        result[name] = {"count": count, "digest": digest}
    return result


def main():
    settings = get_settings()
    url = make_url(settings.database_url.get_secret_value())
    if url.host != "test-db" or not re.fullmatch(
        r"jarvis_restore_drill_[a-f0-9]{8}", url.database or ""
    ):
        raise SystemExit("Refusing migration drill outside an isolated restore database on test-db")
    engine = build_engine(settings)
    config = Config("alembic.ini")
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
            legacy = set(inspect(connection).get_table_names()) - {"alembic_version"}
            before = fingerprint(connection, legacy)
        command.upgrade(config, "0005")
        with engine.connect() as connection:
            assert NEW_TABLES <= set(inspect(connection).get_table_names())

            def include_object(obj, name, type_, reflected, compare_to):
                table = obj if type_ == "table" else getattr(obj, "table", None)
                return table is not None and table.name in NEW_TABLES

            context = MigrationContext.configure(
                connection,
                opts={
                    "include_object": include_object,
                    "compare_type": True,
                },
            )
            assert not compare_metadata(context, Base.metadata), "New ORM/schema mismatch"
            assert before == fingerprint(connection, legacy), "Upgrade changed existing data"
        command.downgrade(config, "0004")
        with engine.connect() as connection:
            assert not NEW_TABLES & set(inspect(connection).get_table_names())
            assert before == fingerprint(connection, legacy), "Downgrade changed existing data"
        command.upgrade(config, "0005")
        command.upgrade(config, "0005")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
            assert before == fingerprint(connection, legacy), "Repeat upgrade changed existing data"
        print(
            json.dumps(
                {
                    "status": "passed",
                    "database": url.database,
                    "legacy_tables": len(legacy),
                    "preserved_rows": sum(row["count"] for row in before.values()),
                    "legacy_fingerprint": hashlib.sha256(
                        json.dumps(before, sort_keys=True).encode()
                    ).hexdigest(),
                    "checks": [
                        "restore_readable",
                        "upgrade",
                        "orm_alignment",
                        "downgrade",
                        "reupgrade",
                        "idempotent_upgrade",
                        "existing_data_unchanged",
                    ],
                }
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
