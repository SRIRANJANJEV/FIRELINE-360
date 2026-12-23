import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.routes.assistant import router as assistant_router
from app.api.routes.blackout import router as blackout_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.fires import router as fires_router
from app.api.routes.health import router as health_router
from app.api.routes.ollama import router as ollama_router
from app.api.routes.reports import router as reports_router
from app.api.routes.risk import router as risk_router
from app.api.routes.weather import router as weather_router
from app.core.config import settings
from app.core.database import engine, init_db
from app.core.observability import configure_logging
from app.version import VERSION
from app.core.rate_limit import limiter
from app.platform.middleware import RequestContextMiddleware
from app.platform.auth import engine_read_guard
from app.platform.routes import router as platform_router
from app.platform.routes_identity import router as identity_router
from app.intelligence.routes import router as intelligence_router
from app.operations.routes import router as operations_router

configure_logging(settings.log_format, settings.log_level)
logger = logging.getLogger("fireline")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    # Initialize Ollama discovery and auto-select model if enabled
    if settings.ollama_auto_discover:
        from app.services.ollama_discovery_service import get_discovery_service
        discovery = get_discovery_service()
        try:
            import asyncio
            result = asyncio.run(discovery.discover())
            if result["available"]:
                validation = discovery.validate_selected_model()
                logger.info("Ollama auto-discovery: %s models found, selected '%s' (%s)",
                           result["model_count"], validation.get("selected"), validation.get("reason"))
            else:
                logger.info("Ollama auto-discovery: service not available (%s)", result.get("error"))
        except Exception as exc:
            logger.warning("Ollama auto-discovery failed: %s", exc)
    logger.info("FIRELINE 360 %s started; database initialised; FIRMS configured: %s", VERSION, settings.firms_configured)
    yield
    # Graceful shutdown: uvicorn stops accepting connections and drains in-flight requests (see --timeout-graceful-shutdown),
    # then the lifespan exits here and pooled database connections are closed.
    engine.dispose()
    logger.info("FIRELINE 360 shut down cleanly")


app = FastAPI(
    title="FIRELINE 360",
    description="Wildfire intelligence platform. FIRMS detections are unverified satellite thermal anomalies. "
                "Decision-support software; not certified for emergency response.",
    version=VERSION,
    lifespan=lifespan,
    docs_url="/docs" if settings.expose_api_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.expose_api_docs else None,
)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """Never leak internals: log the traceback with the request id, return a generic message carrying the same id."""
    rid = getattr(request.state, "request_id", None)
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": rid},
                        headers={"X-Request-ID": rid or ""})

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.allowed_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Response-Time-ms"],
)
app.add_middleware(RequestContextMiddleware)

# Liveness/status stay public. Engine data routers require an authenticated user with engine.read
# (assistant: assistant.use) unless AUTH_ENGINE_READS_PUBLIC=true. Platform/identity routers enforce their own permissions.
app.include_router(health_router, prefix=settings.api_prefix)
for r in (fires_router, weather_router, risk_router, dashboard_router, assistant_router, reports_router, blackout_router, ollama_router):
    app.include_router(r, prefix=settings.api_prefix, dependencies=[Depends(engine_read_guard)])
for r in (platform_router, identity_router, intelligence_router, operations_router):
    app.include_router(r, prefix=settings.api_prefix)

# Un-prefixed liveness probe kept for backwards compatibility.
app.add_api_route("/health", health_router.routes[0].endpoint, methods=["GET"], include_in_schema=False)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
