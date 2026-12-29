from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.auth import User
from app.models.incident import Evidence, Incident
from app.models.investigation import Investigation
from app.models.remediation import RemediationStrategy
from app.services.remediation_service import create_approval_package, generate_remediation_plan

router = APIRouter(prefix="/remediation", tags=["Remediation (Layer 3)"])


def _serialize_strategy(db: Session, st: RemediationStrategy) -> dict[str, Any]:
    inc = db.query(Incident).filter(Incident.id == st.incident_id).first()
    ev_codes = []
    if st.linked_evidence_ids:
        evs = db.query(Evidence).filter(Evidence.id.in_(st.linked_evidence_ids)).all()
        ev_codes = [{"id": e.id, "evidence_code": e.evidence_code, "source_type": e.source_type, "observation_summary": e.observation_summary} for e in evs]

    return {
        "id": st.id,
        "incident_id": st.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "incident_title": inc.title if inc else None,
        "investigation_id": st.investigation_id,
        "hypothesis_id": st.hypothesis_id,
        "title": st.title,
        "strategy_type": st.strategy_type,
        "description": st.description,
        "action_steps": st.action_steps or [],
        "linked_evidence_ids": st.linked_evidence_ids or [],
        "linked_evidence": ev_codes,
        "is_recommended": st.is_recommended,
        "recommendation_reasoning": st.recommendation_reasoning,
        "uncertainty_note": st.uncertainty_note,
        "inherent_risk_score": st.inherent_risk_score,
        "residual_risk_score": st.residual_risk_score,
        "feasibility_score": st.feasibility_score,
        "reversibility_score": st.reversibility_score,
        "business_impact_level": st.business_impact_level,
        "estimated_effort": st.estimated_effort,
        "what_if_analysis": st.what_if_analysis or {},
        "execution_allowed": False,
        "risk_assessment": (
            {
                "inherent_risk": st.risk_assessment.inherent_risk,
                "residual_risk": st.risk_assessment.residual_risk,
                "blast_radius_impact": st.risk_assessment.blast_radius_impact,
                "risk_factors": st.risk_assessment.risk_factors,
                "mitigations": st.risk_assessment.mitigations,
                "methodology": st.risk_assessment.methodology,
            }
            if st.risk_assessment
            else None
        ),
        "validation_plan": (
            {
                "pre_checks": st.validation_plan.pre_checks,
                "post_checks": st.validation_plan.post_checks,
                "success_criteria": st.validation_plan.success_criteria,
                "observation_window": st.validation_plan.observation_window,
            }
            if st.validation_plan
            else None
        ),
        "rollback_plan": (
            {
                "trigger_conditions": st.rollback_plan.trigger_conditions,
                "rollback_steps": st.rollback_plan.rollback_steps,
                "recovery_verification": st.rollback_plan.recovery_verification,
                "estimated_rollback_time": st.rollback_plan.estimated_rollback_time,
                "reversibility_notes": st.rollback_plan.reversibility_notes,
            }
            if st.rollback_plan
            else None
        ),
        "created_at": st.created_at.isoformat(),
    }


@router.get("/strategies")
def list_strategies(
    incident_id: Optional[str] = Query(None),
    investigation_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(RemediationStrategy).filter(RemediationStrategy.tenant_id == current_user.tenant_id)
    if incident_id:
        q = q.filter(RemediationStrategy.incident_id == incident_id)
    if investigation_id:
        q = q.filter(RemediationStrategy.investigation_id == investigation_id)
    items = q.order_by(RemediationStrategy.is_recommended.desc(), RemediationStrategy.created_at.desc()).all()
    return [_serialize_strategy(db, s) for s in items]


class GenerateRequest(BaseModel):
    investigation_id: str


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_strategies(
    payload: GenerateRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    inv = (
        db.query(Investigation)
        .filter(Investigation.id == payload.investigation_id, Investigation.tenant_id == current_user.tenant_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    inc = db.query(Incident).filter(Incident.id == inv.incident_id, Incident.tenant_id == current_user.tenant_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    try:
        strats = generate_remediation_plan(db, current_user.tenant_id, inc, inv, current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [_serialize_strategy(db, s) for s in strats]


class SubmitApprovalRequest(BaseModel):
    strategy_id: str


@router.post("/submit-for-approval", status_code=status.HTTP_201_CREATED)
def submit_for_approval(
    payload: SubmitApprovalRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    strat = (
        db.query(RemediationStrategy)
        .filter(RemediationStrategy.id == payload.strategy_id, RemediationStrategy.tenant_id == current_user.tenant_id)
        .first()
    )
    if not strat:
        raise HTTPException(status_code=404, detail="Remediation strategy not found.")
    try:
        pkg = create_approval_package(db, current_user.tenant_id, strat, current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": pkg.id,
        "status": pkg.status,
        "incident_id": pkg.incident_id,
        "strategy_id": pkg.strategy_id,
        "execution_allowed": False,
        "created_at": pkg.created_at.isoformat(),
    }
