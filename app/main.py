import logging
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import build_engine, check_ready, session_factory
from app.logging_config import configure_logging
from app.models import AuditEvent, CostEntry, Job, Run
from app.queue import IdempotencyConflict, enqueue
from app.schemas import JobCreate, JobView, RunView

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, engine=None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    owns_engine = engine is None
    engine = engine if engine is not None else build_engine(settings)
    factory = session_factory(engine)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if owns_engine:
            engine.dispose()

    app = FastAPI(title="JARVIS Business — MOCK infrastructure", version="0.1.0", lifespan=lifespan)
    app.state.engine = engine

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Pydantic's default 'input' can contain credentials or private payloads.
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {"loc": list(e["loc"]), "type": e["type"], "msg": e["msg"]}
                    for e in exc.errors()
                ]
            },
        )

    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        logger.error(
            "internal_error", extra={"event": "api.error", "error_type": type(exc).__name__}
        )
        return JSONResponse(status_code=500, content={"detail": "Internal service error"})

    bearer = HTTPBearer(auto_error=False)

    def authorize(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if credentials is None or not secrets.compare_digest(
            credentials.credentials.encode(), settings.api_token.get_secret_value().encode()
        ):
            raise HTTPException(status_code=401, detail="Invalid bearer token")

    protected = [Depends(authorize)]

    def owner(x_owner_token: str | None = Header(default=None)):
        if (
            not settings.owner_token
            or not x_owner_token
            or not secrets.compare_digest(
                x_owner_token.encode(), settings.owner_token.get_secret_value().encode()
            )
        ):
            raise HTTPException(status_code=403, detail="Owner authorization required")

    from app.agent_api import router
    from app.errors import DomainError

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        return JSONResponse(status_code=exc.status, content={"detail": exc.code})

    app.include_router(router(factory, settings, authorize, owner))

    @app.get("/health/live")
    def live():
        return {"status": "ok", "mode": settings.mode}

    @app.get("/health/ready")
    def ready():
        try:
            check_ready(engine)
        except Exception:
            raise HTTPException(status_code=503, detail="Database not ready") from None
        return {"status": "ready"}

    @app.post("/v1/jobs", response_model=JobView, status_code=201, dependencies=protected)
    def create_job(
        request: JobCreate,
        response: Response,
        idempotency_key: Annotated[
            str, Header(min_length=8, max_length=128, pattern=r"^[\w.:-]+$")
        ],
    ):
        try:
            with factory.begin() as session:
                job, created = enqueue(session, request, idempotency_key)
                result = JobView.model_validate(job)
        except IdempotencyConflict:
            raise HTTPException(
                status_code=409, detail="Idempotency key payload conflict"
            ) from None
        response.status_code = 201 if created else 200
        return result

    def find_job(session, job_id):
        job = session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return job

    @app.get("/v1/jobs/{job_id}", response_model=JobView, dependencies=protected)
    def read_job(job_id: uuid.UUID):
        with factory() as session:
            return JobView.model_validate(find_job(session, job_id))

    @app.get("/v1/jobs/{job_id}/runs", response_model=list[RunView], dependencies=protected)
    def read_runs(job_id: uuid.UUID):
        with factory() as session:
            find_job(session, job_id)
            return [
                RunView.model_validate(run)
                for run in session.scalars(
                    select(Run).where(Run.job_id == job_id).order_by(Run.attempt)
                )
            ]

    @app.get("/v1/jobs/{job_id}/audit", dependencies=protected)
    def read_audit(job_id: uuid.UUID):
        with factory() as session:
            find_job(session, job_id)
            return [
                {
                    "event": e.event,
                    "run_id": e.run_id,
                    "created_at": e.created_at,
                    "details": e.details,
                }
                for e in session.scalars(
                    select(AuditEvent)
                    .where(AuditEvent.job_id == job_id)
                    .order_by(AuditEvent.created_at)
                )
            ]

    @app.get("/v1/jobs/{job_id}/costs", dependencies=protected)
    def read_costs(job_id: uuid.UUID):
        with factory() as session:
            find_job(session, job_id)
            return [
                {
                    "run_id": c.run_id,
                    "amount": str(c.amount) if c.amount is not None else None,
                    "currency": c.currency,
                    "usage": c.usage,
                    "state": c.state,
                }
                for c in session.scalars(select(CostEntry).join(Run).where(Run.job_id == job_id))
            ]

    dashboard = Path(__file__).resolve().parents[1] / "frontend/dist"
    if dashboard.is_dir():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app
