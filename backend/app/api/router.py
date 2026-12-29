from fastapi import APIRouter

from app.api import (
    agents,
    approvals,
    audit,
    auth,
    data_sources,
    evidence_graph,
    incidents,
    investigations,
    ml,
    monitoring,
    overview,
    remediation,
    settings,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(overview.router)
api_router.include_router(data_sources.router)
api_router.include_router(monitoring.router)
api_router.include_router(incidents.router)
api_router.include_router(investigations.router)
api_router.include_router(evidence_graph.router)
api_router.include_router(remediation.router)
api_router.include_router(approvals.router)
api_router.include_router(ml.router)
api_router.include_router(agents.router)
api_router.include_router(audit.router)
api_router.include_router(settings.router)
