from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.auth import User
from app.models.incident import Alert
from app.models.ingestion import DataSource, LogEntry, Service, TelemetryPoint
from app.services.audit_service import record_audit_event
from app.services.detection_service import run_detection_cycle

router = APIRouter(prefix="/monitoring", tags=["Monitoring & Layer 1 Detection"])


@router.get("/summary")
def monitoring_summary(
    service: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = current_user.tenant_id
    sources = db.query(DataSource).filter(DataSource.tenant_id == tid).all()
    services = db.query(Service).filter(Service.tenant_id == tid).order_by(Service.name.asc()).all()

    tel_q = db.query(TelemetryPoint).filter(TelemetryPoint.tenant_id == tid)
    log_q = db.query(LogEntry).filter(LogEntry.tenant_id == tid)
    alert_q = db.query(Alert).filter(Alert.tenant_id == tid)
    if service:
        tel_q = tel_q.filter(TelemetryPoint.service_name == service)
        log_q = log_q.filter(LogEntry.service_name == service)
        alert_q = alert_q.filter(Alert.service_name == service)

    telemetry = tel_q.order_by(TelemetryPoint.timestamp.asc().nullslast()).limit(250).all()
    logs = log_q.order_by(LogEntry.timestamp.desc().nullslast()).limit(150).all()
    alerts = alert_q.order_by(Alert.detected_at.desc()).limit(100).all()

    has_data = bool(telemetry or logs or alerts)

    return {
        "has_data": has_data,
        "data_sources": [
            {
                "id": ds.id,
                "name": ds.name,
                "source_type": ds.source_type,
                "status": ds.status,
                "total_records": ds.total_records,
                "last_ingested_at": ds.last_ingested_at.isoformat() if ds.last_ingested_at else None,
            }
            for ds in sources
        ],
        "services": [
            {
                "id": s.id,
                "name": s.name,
                "health_status": s.health_status,
                "health_score": s.health_score,
                "last_signal_at": s.last_signal_at.isoformat() if s.last_signal_at else None,
            }
            for s in services
        ],
        "telemetry": [
            {
                "id": t.id,
                "service_name": t.service_name,
                "metric_name": t.metric_name,
                "metric_value": t.metric_value,
                "unit": t.unit,
                "threshold_upper": t.threshold_upper,
                "threshold_lower": t.threshold_lower,
                "is_anomaly": t.is_anomaly,
                "anomaly_score": t.anomaly_score,
                "timestamp": t.timestamp.isoformat() if t.timestamp else t.created_at.isoformat(),
            }
            for t in telemetry
        ],
        "logs": [
            {
                "id": l.id,
                "service_name": l.service_name,
                "level": l.level,
                "message": l.message,
                "error_code": l.error_code,
                "trace_id": l.trace_id,
                "is_anomalous": l.is_anomalous,
                "pii_masked": l.pii_masked,
                "timestamp": l.timestamp.isoformat() if l.timestamp else l.created_at.isoformat(),
            }
            for l in logs
        ],
        "alerts": [
            {
                "id": a.id,
                "incident_id": a.incident_id,
                "service_name": a.service_name,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "description": a.description,
                "detected_value": a.detected_value,
                "threshold_value": a.threshold_value,
                "is_false_positive": a.is_false_positive,
                "detected_at": a.detected_at.isoformat(),
            }
            for a in alerts
        ],
    }


class RunDetectionRequest(BaseModel):
    service_filter: Optional[str] = None


@router.post("/run-detection")
def trigger_detection(
    payload: RunDetectionRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    return run_detection_cycle(
        db=db,
        tenant_id=current_user.tenant_id,
        user=current_user,
        service_filter=payload.service_filter,
    )


@router.post("/alerts/{alert_id}/false-positive")
def mark_alert_false_positive(
    alert_id: str,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    alert = db.query(Alert).filter(Alert.id == alert_id, Alert.tenant_id == current_user.tenant_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.is_false_positive = not alert.is_false_positive
    record_audit_event(
        db, current_user.tenant_id, "alert_false_positive_toggled", "alert",
        f"Marked alert '{alert.title}' false_positive={alert.is_false_positive}.",
        resource_id=alert.id, actor=current_user,
    )
    db.commit()
    return {"id": alert.id, "is_false_positive": alert.is_false_positive}
