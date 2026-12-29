import hashlib
import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent, Notification
from app.models.auth import User
from app.models.base import utcnow


def _compute_hash(
    prev_hash: Optional[str],
    tenant_id: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    summary: str,
    details: Optional[dict[str, Any]],
    timestamp_iso: str,
) -> str:
    payload = json.dumps(
        {
            "prev_hash": prev_hash or "",
            "tenant_id": tenant_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id or "",
            "summary": summary,
            "details": details or {},
            "timestamp": timestamp_iso,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_audit_event(
    db: Session,
    tenant_id: str,
    action: str,
    resource_type: str,
    summary: str,
    resource_id: Optional[str] = None,
    actor: Optional[User] = None,
    details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditEvent:
    last = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    now = utcnow()
    prev_hash = last.event_hash if last else None
    event_hash = _compute_hash(
        prev_hash=prev_hash,
        tenant_id=tenant_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        summary=summary,
        details=details,
        timestamp_iso=now.isoformat(),
    )
    event = AuditEvent(
        tenant_id=tenant_id,
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else None,
        actor_role=actor.role if actor else "system",
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        summary=summary,
        details=details or {},
        ip_address=ip_address,
        prev_hash=prev_hash,
        event_hash=event_hash,
        created_at=now,
    )
    db.add(event)
    db.flush()
    return event


def verify_audit_chain(db: Session, tenant_id: str) -> dict[str, Any]:
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .all()
    )
    if not events:
        return {"verified": True, "checked_events": 0, "broken_at_id": None}
    expected_prev: Optional[str] = None
    for ev in events:
        if ev.prev_hash != expected_prev:
            return {"verified": False, "checked_events": len(events), "broken_at_id": ev.id}
        expected_prev = ev.event_hash
    return {"verified": True, "checked_events": len(events), "broken_at_id": None}


def create_notification(
    db: Session,
    tenant_id: str,
    title: str,
    message: str,
    level: str = "info",
    link_path: Optional[str] = None,
) -> Notification:
    notif = Notification(
        tenant_id=tenant_id,
        title=title[:200],
        message=message,
        level=level,
        link_path=link_path,
        is_read=False,
    )
    db.add(notif)
    db.flush()
    return notif
