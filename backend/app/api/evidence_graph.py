from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.auth import User
from app.models.ingestion import Service, ServiceDependency
from app.services.graph_service import build_evidence_graph, compute_blast_radius

router = APIRouter(prefix="/evidence-graph", tags=["Evidence Graph"])


@router.get("")
def get_graph(
    incident_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_evidence_graph(db=db, tenant_id=current_user.tenant_id, incident_id=incident_id)


@router.get("/blast-radius")
def get_blast_radius(
    services: str = Query(..., description="Comma-separated root service names"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    root_list = [s.strip() for s in services.split(",") if s.strip()]
    return compute_blast_radius(db=db, tenant_id=current_user.tenant_id, root_services=root_list)


@router.get("/dependencies")
def list_dependencies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = current_user.tenant_id
    svcs = {s.id: s.name for s in db.query(Service).filter(Service.tenant_id == tid).all()}
    deps = db.query(ServiceDependency).filter(ServiceDependency.tenant_id == tid).all()
    return [
        {
            "id": d.id,
            "source_service": svcs.get(d.source_service_id, d.source_service_id),
            "target_service": svcs.get(d.target_service_id, d.target_service_id),
            "relationship_type": d.relationship_type,
            "confidence": d.confidence,
        }
        for d in deps
    ]
