from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.auth import User
from app.models.incident import Evidence, Incident
from app.models.investigation import AgentExecution, Hypothesis, Investigation
from app.services.investigation_engine import run_investigation

router = APIRouter(prefix="/investigations", tags=["Investigations (Layer 2)"])


def _serialize_investigation(db: Session, inv: Investigation) -> dict[str, Any]:
    hyps = (
        db.query(Hypothesis)
        .filter(Hypothesis.investigation_id == inv.id)
        .order_by(Hypothesis.rank.asc())
        .all()
    )
    ev_items = (
        db.query(Evidence)
        .filter(Evidence.tenant_id == inv.tenant_id, Evidence.incident_id == inv.incident_id)
        .all()
    )
    ev_map = {e.id: {"id": e.id, "evidence_code": e.evidence_code, "source_type": e.source_type, "observation_summary": e.observation_summary, "service_name": e.service_name, "observed_at": e.observed_at.isoformat() if e.observed_at else None} for e in ev_items}
    execs = (
        db.query(AgentExecution)
        .filter(AgentExecution.investigation_id == inv.id)
        .order_by(AgentExecution.execution_order.asc())
        .all()
    )
    inc = db.query(Incident).filter(Incident.id == inv.incident_id).first()
    return {
        "id": inv.id,
        "incident_id": inv.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "incident_title": inc.title if inc else None,
        "status": inv.status,
        "llm_mode": inv.llm_mode,
        "llm_model_used": inv.llm_model_used,
        "llm_status": inv.llm_status,
        "incident_understanding": inv.incident_understanding,
        "log_analysis": inv.log_analysis,
        "metric_analysis": inv.metric_analysis,
        "dependency_analysis": inv.dependency_analysis,
        "blast_radius": inv.blast_radius,
        "timeline": inv.timeline or [],
        "missing_information": inv.missing_information or [],
        "facts": inv.facts or [],
        "assumptions": inv.assumptions or [],
        "summary": inv.summary,
        "abstained": inv.abstained,
        "abstain_reason": inv.abstain_reason,
        "overall_confidence": inv.overall_confidence,
        "uncertainty_note": inv.uncertainty_note,
        "error_message": inv.error_message,
        "started_at": inv.started_at.isoformat() if inv.started_at else None,
        "completed_at": inv.completed_at.isoformat() if inv.completed_at else None,
        "evidence": list(ev_map.values()),
        "hypotheses": [
            {
                "id": h.id,
                "rank": h.rank,
                "title": h.title,
                "description": h.description,
                "category": h.category,
                "suspected_service": h.suspected_service,
                "status": h.status,
                "confidence_score": h.confidence_score,
                "uncertainty_level": h.uncertainty_level,
                "supporting_evidence_ids": h.supporting_evidence_ids or [],
                "supporting_evidence": [ev_map[eid] for eid in (h.supporting_evidence_ids or []) if eid in ev_map],
                "contradicting_evidence_ids": h.contradicting_evidence_ids or [],
                "contradicting_evidence": [ev_map[eid] for eid in (h.contradicting_evidence_ids or []) if eid in ev_map],
                "counterfactual_assessment": h.counterfactual_assessment,
                "missing_evidence": h.missing_evidence or [],
                "reasoning": h.reasoning,
                "is_verified_fact": h.is_verified_fact,
            }
            for h in hyps
        ],
        "agent_executions": [
            {
                "id": ex.id,
                "agent_name": ex.agent_name,
                "execution_order": ex.execution_order,
                "status": ex.status,
                "duration_ms": ex.duration_ms,
                "error_message": ex.error_message,
                "started_at": ex.started_at.isoformat(),
                "completed_at": ex.completed_at.isoformat() if ex.completed_at else None,
            }
            for ex in execs
        ],
    }


@router.get("")
def list_investigations(
    incident_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Investigation).filter(Investigation.tenant_id == current_user.tenant_id)
    if incident_id:
        q = q.filter(Investigation.incident_id == incident_id)
    items = q.order_by(Investigation.created_at.desc()).limit(50).all()
    return [_serialize_investigation(db, inv) for inv in items]


@router.get("/{investigation_id}")
def get_investigation(
    investigation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = (
        db.query(Investigation)
        .filter(Investigation.id == investigation_id, Investigation.tenant_id == current_user.tenant_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    return _serialize_investigation(db, inv)


class StartInvestigationRequest(BaseModel):
    incident_id: str


@router.post("/start", status_code=status.HTTP_201_CREATED)
def start_investigation(
    payload: StartInvestigationRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    incident = (
        db.query(Incident)
        .filter(Incident.id == payload.incident_id, Incident.tenant_id == current_user.tenant_id)
        .first()
    )
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found.")
    inv = run_investigation(db=db, tenant_id=current_user.tenant_id, incident=incident, user=current_user)
    return _serialize_investigation(db, inv)
