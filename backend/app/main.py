from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.models import Base
from app.services.cli_setup import bootstrap_admin

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_directories()
    Base.metadata.create_all(bind=engine)
    # Optional controlled admin bootstrap via environment variables only (never hardcoded fake accounts)
    if settings.bootstrap_admin_email and settings.bootstrap_admin_password:
        db = SessionLocal()
        try:
            bootstrap_admin(
                db=db,
                email=settings.bootstrap_admin_email,
                password=settings.bootstrap_admin_password,
                full_name=settings.bootstrap_admin_name,
                tenant_name=settings.bootstrap_tenant_name,
            )
        finally:
            db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI-Powered Incident Detection, Investigation, Root Cause Analysis and "
        "Safe Remediation Decision Support Platform. Strictly read-only (execution_allowed=false)."
    ),
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-EvidenceGraph-ReadOnly"] = "execution_allowed=false"
    return response


@app.exception_handler(Exception)
async def safe_exception_handler(_request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred.", "error_type": type(exc).__name__},
    )


@app.get("/api/health", tags=["Health"])
def health_check():
    db_ok = False
    db_error = None
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        db_error = str(exc)

    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "database": "connected" if db_ok else "unavailable",
        "database_error": db_error,
        "database_dialect": engine.dialect.name,
        "execution_allowed": False,
    }


app.include_router(api_router, prefix="/api/v1")
