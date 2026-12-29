from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.auth import User
from app.models.incident import Evidence, Incident
from app.models.remediation import ApprovalDecision, ApprovalPackage, RemediationStrategy
from app.services.remediation_service import record_human_decision

router = APIRouter(prefix="/approvals", tags=["Approval Center"])


def _serialize_package(db: Session, pkg: ApprovalPackage) -> dict[str, Any]:
    inc = db.query(Incident).filter(Incident.id == pkg.incident_id).first()
    strat = db.query(RemediationStrategy).filter(RemediationStrategy.id == pkg.strategy_id).first()
    evs = (
        db.query(Evidence).filter(Evidence.id.in_(pkg.evidence_refs)).all()
        if pkg.evidence_refs
        else []
    )
    return {
        "id": pkg.id,
        "incident_id": pkg.incident_id,
        "incident_code": inc.incident_code if inc else None,
        "incident_title": inc.title if inc else None,
        "incident_severity": inc.severity if inc else None,
        "investigation_id": pkg.investigation_id,
        "strategy_id": pkg.strategy_id,
        "strategy_title": strat.title if strat else None,
        "strategy_type": strat.strategy_type if strat else None,
        "status": pkg.status,
        "summary": pkg.summary,
        "root_cause_summary": pkg.root_cause_summary,
        "evidence_refs": [
            {"id": e.id, "evidence_code": e.evidence_code, "source_type": e.source_type, "observation_summary": e.observation_summary}
            for e in evs
        ],
        "risk_summary": pkg.risk_summary,
        "validation_summary": pkg.validation_summary,
        "rollback_summary": pkg.rollback_summary,
        "execution_allowed": False,
        "created_at": pkg.created_at.isoformat(),
        "decisions": [
            {
                "id": d.id,
                "decision": d.decision,
                "reasoning": d.reasoning,
                "decided_by_name": d.decided_by_name,
                "decided_by_role": d.decided_by_role,
                "execution_allowed": False,
                "decided_at": d.decided_at.isoformat(),
            }
            for d in sorted(pkg.decisions, key=lambda x: x.decided_at, reverse=True)
        ],
    }


@router.get("/packages")
def list_packages(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ApprovalPackage).filter(ApprovalPackage.tenant_id == current_user.tenant_id)
    if status_filter:
        q = q.filter(ApprovalPackage.status == status_filter)
    pkgs = q.order_by(ApprovalPackage.created_at.desc()).all()
    return [_serialize_package(db, p) for p in pkgs]


class DecisionRequest(BaseModel):
    decision: str = Field(..., description="approved, rejected, or further_investigation_requested")
    reasoning: str = Field(..., min_length=5, max_length=2000)


@router.post("/packages/{package_id}/decide")
def decide_package(
    package_id: str,
    payload: DecisionRequest,
    current_user: User = Depends(require_roles("approver", "admin")),
    db: Session = Depends(get_db),
):
    pkg = (
        db.query(ApprovalPackage)
        .filter(ApprovalPackage.id == package_id, ApprovalPackage.tenant_id == current_user.tenant_id)
        .first()
    )
    if not pkg:
        raise HTTPException(status_code=404, detail="Approval package not found.")
    try:
        dec = record_human_decision(
            db=db,
            tenant_id=current_user.tenant_id,
            package=pkg,
            decision=payload.decision,
            reasoning=payload.reasoning,
            user=current_user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": dec.id,
        "package_id": dec.package_id,
        "decision": dec.decision,
        "reasoning": dec.reasoning,
        "decided_by_name": dec.decided_by_name,
        "decided_by_role": dec.decided_by_role,
        "execution_allowed": False,
        "decided_at": dec.decided_at.isoformat(),
        "notice": "Decision recorded for audit. No infrastructure operation was executed.",
    }
