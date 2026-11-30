"""FastAPI application entry point."""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from fastapi.responses import Response
from time import perf_counter
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.patients import router as patients_router
from app.api.workspace import router as workspace_router, chat_store
from app.api.management import router as management_router
from app.api.organizations import router as organizations_router
from app.api.themes import router as themes_router
from app.api.integrations import router as integrations_router
from app.config import get_settings
from app.rag.service import rag_service

settings = get_settings()


@asynccontextmanager
async def lifespan(application: FastAPI):
    if getattr(application.state, "skip_external_services", False):
        yield
        return
    await chat_store.initialize()
    await rag_service.initialize()
    yield
    await chat_store.close()
    await rag_service.close()


app = FastAPI(
    title=settings.app_name, version=settings.app_version, lifespan=lifespan,
    description="SmartDoctor document workspace and evidence-grounded RAG prototype. Not a diagnostic or prescribing system.",
    docs_url="/docs" if settings.app_env != "production" else None, redoc_url=None,
)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(patients_router)
app.include_router(workspace_router)
app.include_router(management_router)
app.include_router(organizations_router)
app.include_router(themes_router)
app.include_router(integrations_router)

# Prometheus HTTP request and latency metrics (bounded labels; no patient data).
HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "handler", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency", ["method", "handler"])

@app.middleware("http")
async def collect_http_metrics(request, call_next):
    started = perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    handler = getattr(route, "path", request.url.path)
    HTTP_REQUESTS.labels(request.method, handler, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.method, handler).observe(perf_counter() - started)
    return response

@app.get("/metrics", include_in_schema=False)
async def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
