from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.audit import AuditEvent, Notification
from app.models.auth import User
from app.models.incident import Alert, Incident
from app.models.ingestion import DataSource, LogEntry, Service, TelemetryPoint
from app.models.investigation import Investigation
from app.models.ml import MLModel
from app.models.remediation import ApprovalPackage

router = APIRouter(prefix="/overview", tags=["Overview"])


@router.get("")
def get_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = current_user.tenant_id

    incidents = db.query(Incident).filter(Incident.tenant_id == tid).all()
    data_sources = db.query(DataSource).filter(DataSource.tenant_id == tid).all()
    services = db.query(Service).filter(Service.tenant_id == tid).all()
    investigations = db.query(Investigation).filter(Investigation.tenant_id == tid).all()
    approvals = db.query(ApprovalPackage).filter(ApprovalPackage.tenant_id == tid).all()
    alerts_count = db.query(Alert).filter(Alert.tenant_id == tid, Alert.is_false_positive.is_(False)).count()
    logs_count = db.query(LogEntry).filter(LogEntry.tenant_id == tid).count()
    telemetry_count = db.query(TelemetryPoint).filter(TelemetryPoint.tenant_id == tid).count()
    trained_models = db.query(MLModel).filter(MLModel.tenant_id == tid, MLModel.status == "trained").count()

    recent_audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == tid)
        .order_by(AuditEvent.created_at.desc())
        .limit(10)
        .all()
    )

    unread_notifications = (
        db.query(Notification)
        .filter(Notification.tenant_id == tid, Notification.is_read.is_(False))
        .count()
    )

    has_any_data = bool(incidents or data_sources or logs_count or telemetry_count)

    # Genuine incident trend by calendar date (empty list when no incidents exist)
    day_counts: Counter = Counter()
    for inc in incidents:
        dt = inc.occurred_at or inc.created_at
        if dt:
            day_counts[dt.strftime("%Y-%m-%d")] += 1
    incident_trend = [{"date": d, "count": c} for d, c in sorted(day_counts.items())]

    status_counts = dict(Counter(i.status for i in incidents))
    severity_counts = dict(Counter(i.severity for i in incidents))
    inv_status_counts = dict(Counter(i.status for i in investigations))
    service_health_counts = dict(Counter(s.health_status for s in services))
    ds_status_counts = dict(Counter(ds.status for ds in data_sources))

    return {
        "has_data": has_any_data,
        "execution_allowed": False,
        "kpis": {
            "total_incidents": len(incidents),
            "critical_incidents": sum(1 for i in incidents if i.severity == "critical" and not i.is_false_positive),
            "active_alerts": alerts_count,
            "investigations_total": len(investigations),
            "investigations_completed": sum(1 for i in investigations if i.status == "completed"),
            "pending_approvals": sum(1 for a in approvals if a.status == "pending"),
            "data_sources_total": len(data_sources),
            "services_total": len(services),
            "logs_ingested": logs_count,
            "telemetry_points": telemetry_count,
            "trained_models": trained_models,
            "unread_notifications": unread_notifications,
        },
        "distributions": {
            "incident_by_status": status_counts,
            "incident_by_severity": severity_counts,
            "investigation_by_status": inv_status_counts,
            "service_health": service_health_counts,
            "data_source_status": ds_status_counts,
        },
        "incident_trend": incident_trend,
        "services": [
            {
                "id": s.id,
                "name": s.name,
                "health_status": s.health_status,
                "health_score": s.health_score,
                "last_signal_at": s.last_signal_at.isoformat() if s.last_signal_at else None,
            }
            for s in services[:12]
        ],
        "recent_activity": [
            {
                "id": ev.id,
                "action": ev.action,
                "resource_type": ev.resource_type,
                "summary": ev.summary,
                "actor_email": ev.actor_email,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in recent_audit
        ],
    }


@router.get("/notifications")
def list_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = (
        db.query(Notification)
        .filter(Notification.tenant_id == current_user.tenant_id)
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "level": n.level,
            "link_path": n.link_path,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in items
    ]


@router.post("/notifications/mark-read")
def mark_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter(
        Notification.tenant_id == current_user.tenant_id,
        Notification.is_read.is_(False),
    ).update({"is_read": True})
    db.commit()
    return {"status": "ok"}
