"""FastAPI application entrypoint, lifespan management, and request middleware."""

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import prometheus_fastapi_instrumentator.routing as _prom_routing
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.routing import Match

from app.api.analytics import router as analytics_router
from app.api.health import router as health_router
from app.api.hitl import router as hitl_router
from app.api.models import router as models_router
from app.api.prompts import router as prompts_router
from app.api.rag import router as rag_router
from app.api.reviews import router as reviews_router
from app.api.webhooks import router as webhooks_router
from app.core.config import get_settings
from app.core.logging import bind_request_id, clear_request_context, configure_logging, get_logger
from app.db.mongodb import close_mongo, ensure_mongo_indexes, init_mongo
from app.db.postgres import dispose_postgres, init_postgres
from app.db.redis import close_redis, init_redis


def _compat_get_route_name(
    scope: dict[str, Any], routes: list[Any], route_name: str | None = None
) -> str | None:
    """Resolve route templates safely when FastAPI uses _IncludedRouter."""
    for route in routes:
        match, child_scope = route.matches(scope)
        if match == Match.FULL:
            if hasattr(route, "path"):
                route_name = str(route.path)
            elif hasattr(route, "routes"):
                route_name = _compat_get_route_name(child_scope, list(route.routes), route_name)
        elif match == Match.PARTIAL and route_name is None and hasattr(route, "routes"):
            route_name = _compat_get_route_name(child_scope, list(route.routes), route_name)
    return route_name


_prom_routing._get_route_name = _compat_get_route_name  # type: ignore[assignment]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging and async storage clients on startup; clean up on shutdown."""
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger("app.lifespan")

    init_postgres(settings)
    init_mongo(settings)
    init_redis(settings)
    try:
        await ensure_mongo_indexes(settings)
    except Exception as exc:
        logger.warning("mongo_index_init_skipped", error=str(exc))
    logger.info("mergeguard_startup_complete", env=settings.app_env)

    try:
        yield
    finally:
        await dispose_postgres()
        close_mongo()
        await close_redis()
        logger.info("mergeguard_shutdown_complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    application = FastAPI(
        title="MergeGuard AI",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_id_logging_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        bind_request_id(request_id)
        logger = get_logger("app.http")
        start = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            clear_request_context()

        response.headers["X-Request-ID"] = request_id
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            latency_ms=latency_ms,
            request_id=request_id,
        )
        return response

    application.include_router(health_router)
    application.include_router(models_router)
    application.include_router(rag_router)
    application.include_router(reviews_router)
    application.include_router(webhooks_router)
    application.include_router(hitl_router)
    application.include_router(prompts_router)
    application.include_router(analytics_router)

    Instrumentator().instrument(application).expose(
        application, endpoint="/metrics", include_in_schema=True
    )
    return application


app = create_app()
