import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import Settings
from app.db import build_engine, session_factory


@pytest.fixture(scope="session")
def settings():
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://unused@127.0.0.1:1/jarvis_test",
        api_token="unit-test-token-" + "x" * 32,
    )


@pytest.fixture(scope="session")
def pg_engine():
    url = os.environ.get("JARVIS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set JARVIS_TEST_DATABASE_URL or run scripts/test.ps1")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql" or parsed.database != "jarvis_test":
        pytest.fail("Tests may only use the isolated PostgreSQL jarvis_test database")
    old = {key: os.environ.get(key) for key in ("JARVIS_DATABASE_URL", "JARVIS_API_TOKEN")}
    os.environ["JARVIS_DATABASE_URL"] = url
    os.environ["JARVIS_API_TOKEN"] = "integration-test-" + "x" * 32
    engine = build_engine(Settings(_env_file=None))
    config = Config("alembic.ini")
    try:
        # URL guard above permits only the explicitly isolated jarvis_test database.
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        command.upgrade(config, "head")
        command.check(config)
        # A real rollback and re-upgrade verifies the migration against an empty DB.
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@pytest.fixture
def factory(pg_engine):
    with pg_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE jobs, runs, effect_receipts, cost_entries, audit_events, agents, "
                "prompt_versions, model_routes, budget_accounts, approvals, workflows, "
                "source_observations, research_portfolios, schedules, worker_heartbeats CASCADE"
            )
        )
    return session_factory(pg_engine)


@pytest.fixture(autouse=True)
def quick_photos(request, monkeypatch):
    """One marked test renders for real; elsewhere a drawn picture saves a minute per product."""
    if request.node.get_closest_marker("real_photos"):
        return
    from app.product_sandbox import ProductSandbox

    run = ProductSandbox.run

    def quick(self, tool, args, **options):
        if tool != "blender" or "photos" not in args:
            return run(self, tool, args, **options)
        from PIL import Image, ImageDraw

        from app.dynamic_products import PHOTOS

        assert self.read("openscad.stl")
        for name in PHOTOS:
            image = Image.new("RGB", (800, 600), "white")
            ImageDraw.Draw(image).rectangle((200, 200, 500, 400), fill="teal")
            image.save(self.directory / name)
        self.commands.append({"tool": tool, "seconds": 0.0, "exit_code": 0})

    monkeypatch.setattr(ProductSandbox, "run", quick)
