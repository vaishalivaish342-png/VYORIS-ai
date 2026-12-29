from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import mask_sensitive_text
from app.models.audit import TenantConfig
from app.models.auth import User
from app.models.base import utcnow
from app.models.incident import Alert, Evidence, Incident, IncidentEvent
from app.models.ingestion import Service
from app.services.audit_service import create_notification, record_audit_event

router = APIRouter(prefix="/incidents", tags=["Incidents"])


def _serialize_incident(inc: Incident, include_details: bool = False) -> dict[str, Any]:
    data = {
        "id": inc.id,
        "incident_code": inc.incident_code,
        "title": inc.title,
        "description": inc.description,
        "source": inc.source,
        "severity": inc.severity,
        "classification": inc.classification,
        "status": inc.status,
        "affected_services": inc.affected_services or [],
        "supporting_signals": inc.supporting_signals or {},
        "detection_explanation": inc.detection_explanation,
        "detection_method": inc.detection_method,
        "confidence_score": inc.confidence_score,
        "is_false_positive": inc.is_false_positive,
        "false_positive_reason": inc.false_positive_reason,
        "occurred_at": inc.occurred_at.isoformat() if inc.occurred_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "execution_allowed": False,
        "created_at": inc.created_at.isoformat(),
        "updated_at": inc.updated_at.isoformat(),
    }
    if include_details:
        data["evidence"] = [
            {
                "id": e.id,
                "evidence_code": e.evidence_code,
                "source_type": e.source_type,
                "source_name": e.source_name,
                "service_name": e.service_name,
                "observed_at": e.observed_at.isoformat() if e.observed_at else None,
                "content": e.content,
                "observation_summary": e.observation_summary,
                "fact_type": e.fact_type,
                "relevance_score": e.relevance_score,
            }
            for e in inc.evidence_items
        ]
        data["events"] = [
            {
                "id": ev.id,
                "from_status": ev.from_status,
                "to_status": ev.to_status,
                "actor_name": ev.actor_name,
                "note": ev.note,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in sorted(inc.events, key=lambda x: x.created_at)
        ]
    return data


@router.get("")
def list_incidents(
    search: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Incident).filter(Incident.tenant_id == current_user.tenant_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(or_(Incident.title.ilike(like), Incident.incident_code.ilike(like), Incident.description.ilike(like)))
    if severity:
        q = q.filter(Incident.severity == severity.lower())
    if status_filter:
        q = q.filter(Incident.status == status_filter.lower())
    total = q.count()
    items = q.order_by(Incident.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_incident(i) for i in items],
    }


class SubmitIncidentRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5)
    severity: str = Field(default="medium")
    classification: str = Field(default="unclassified")
    source: str = Field(default="manual_submission", max_length=120)
    affected_services: list[str] = Field(default_factory=list)
    occurred_at: Optional[datetime] = None


@router.post("", status_code=status.HTTP_201_CREATED)
def submit_incident(
    payload: SubmitIncidentRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    sev = payload.severity.lower()
    if sev not in {"critical", "high", "medium", "low", "info"}:
        raise HTTPException(status_code=400, detail="Invalid severity level.")

    cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == current_user.tenant_id).first()
    mask_on = True if cfg is None else cfg.pii_masking_enabled
    title_s = mask_sensitive_text(payload.title)[0] if mask_on else payload.title
    desc_s = mask_sensitive_text(payload.description)[0] if mask_on else payload.description

    existing_n = db.query(Incident).filter(Incident.tenant_id == current_user.tenant_id).count()
    code = f"INC-{existing_n + 1:04d}"
    svcs = [s.strip() for s in payload.affected_services if s.strip()]
    for s_name in svcs:
        if not db.query(Service).filter(Service.tenant_id == current_user.tenant_id, Service.name == s_name).first():
            db.add(Service(tenant_id=current_user.tenant_id, name=s_name, health_status="unknown", last_signal_at=payload.occurred_at))

    inc = Incident(
        tenant_id=current_user.tenant_id,
        incident_code=code,
        title=title_s.strip(),
        description=desc_s.strip(),
        source=payload.source.strip(),
        severity=sev,
        classification=payload.classification.strip() or "unclassified",
        status="validated",
        affected_services=svcs,
        supporting_signals={"submitted_by": current_user.email},
        detection_explanation=f"Manually submitted and validated by {current_user.full_name}.",
        detection_method="user_submission",
        occurred_at=payload.occurred_at,
        created_by=current_user.id,
        execution_allowed=False,
    )
    db.add(inc)
    db.flush()

    db.add(
        Evidence(
            tenant_id=current_user.tenant_id,
            incident_id=inc.id,
            evidence_code=f"EV-{code}-001",
            source_type="user_input",
            source_ref_id=inc.id,
            source_name=f"manual:{current_user.email}",
            service_name=svcs[0] if svcs else None,
            observed_at=payload.occurred_at,
            content=desc_s.strip(),
            observation_summary=title_s.strip(),
            fact_type="fact",
            relevance_score=1.0,
        )
    )
    db.add(
        IncidentEvent(
            tenant_id=current_user.tenant_id,
            incident_id=inc.id,
            from_status="submitted",
            to_status="validated",
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            note="Incident signal submitted and passed schema validation.",
        )
    )
    record_audit_event(
        db, current_user.tenant_id, "incident_submitted", "incident",
        f"Submitted incident {code}: {title_s[:120]}",
        resource_id=inc.id, actor=current_user,
    )
    create_notification(
        db, current_user.tenant_id,
        title=f"Incident submitted: {code}",
        message=title_s[:160],
        level="warning" if sev in {"critical", "high"} else "info",
        link_path="/incidents",
    )
    db.commit()
    db.refresh(inc)
    return _serialize_incident(inc, include_details=True)


@router.get("/{incident_id}")
def get_incident(
    incident_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id, Incident.tenant_id == current_user.tenant_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    data = _serialize_incident(inc, include_details=True)
    alerts = db.query(Alert).filter(Alert.incident_id == inc.id, Alert.tenant_id == current_user.tenant_id).all()
    data["alerts"] = [
        {"id": a.id, "title": a.title, "severity": a.severity, "alert_type": a.alert_type, "service_name": a.service_name, "detected_at": a.detected_at.isoformat()}
        for a in alerts
    ]
    return data


class UpdateStatusRequest(BaseModel):
    status: str
    note: str = Field(..., min_length=3)
    false_positive_reason: Optional[str] = None


@router.patch("/{incident_id}/status")
def update_incident_status(
    incident_id: str,
    payload: UpdateStatusRequest,
    current_user: User = Depends(require_roles("engineer", "approver", "admin")),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id, Incident.tenant_id == current_user.tenant_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    allowed = {"validated", "detected", "investigating", "diagnosed", "awaiting_approval", "decision_recorded", "resolved", "closed", "false_positive"}
    target = payload.status.lower()
    if target not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid lifecycle status. Allowed: {sorted(allowed)}.")
    if target in {"resolved", "closed"} and inc.status not in {"decision_recorded", "resolved", "false_positive"}:
        raise HTTPException(
            status_code=400,
            detail="Incidents can only move to resolved/closed after a decision is recorded in Approval Center (or marked false_positive).",
        )

    old = inc.status
    inc.status = target
    if target == "false_positive":
        inc.is_false_positive = True
        inc.false_positive_reason = payload.false_positive_reason or payload.note
    if target in {"resolved", "closed"}:
        inc.resolved_at = utcnow()

    db.add(
        IncidentEvent(
            tenant_id=current_user.tenant_id,
            incident_id=inc.id,
            from_status=old,
            to_status=target,
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            note=payload.note.strip(),
        )
    )
    record_audit_event(
        db, current_user.tenant_id, "incident_status_updated", "incident",
        f"{inc.incident_code} transitioned {old} -> {target}.",
        resource_id=inc.id, actor=current_user, details={"note": payload.note.strip()},
    )
    db.commit()
    db.refresh(inc)
    return _serialize_incident(inc, include_details=True)
