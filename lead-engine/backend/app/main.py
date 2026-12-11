from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.agents.scheduler import Scheduler
from app.api import (
    agents,
    auth,
    calls,
    catalog,
    data,
    insights,
    integrations,
    intel,
    knowledge,
    leads,
    me,
    misc,
    models,
    org,
    outreach,
    users,
    webhooks,
)
from app.core.config import get_settings
from app.db.session import dispose_engine, get_engine
from app.services.images import uploads_root


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_engine()
    scheduler = Scheduler() if get_settings().scheduler else None
    if scheduler:
        scheduler.start()
    yield
    if scheduler:
        await scheduler.stop()
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="LEAD ENGINE API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if s.is_dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if s.is_dev else None,
    )
    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=s.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    for module in (auth, me, users, org, integrations, misc, leads, catalog, data, insights, agents, models, webhooks,
                   outreach, calls, intel, knowledge):
        app.include_router(module.router, prefix="/api/v1")
    # Uploaded pictures: random file names, re-encoded on upload (WebP; PNG for pictures used in emails).
    app.mount("/api/v1/files", StaticFiles(directory=uploads_root()), name="files")
    return app


app = create_app()
