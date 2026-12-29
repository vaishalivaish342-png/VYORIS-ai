from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.auth import User
from app.models.incident import Incident
from app.models.investigation import AgentExecution, Investigation

router = APIRouter(prefix="/agents", tags=["Agent Runs"])


@router.get("/runs")
def list_agent_runs(
    investigation_id: Optional[str] = Query(None),
    incident_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = current_user.tenant_id
    q = db.query(AgentExecution).filter(AgentExecution.tenant_id == tid)
    if investigation_id:
        q = q.filter(AgentExecution.investigation_id == investigation_id)
    if incident_id:
        q = q.filter(AgentExecution.incident_id == incident_id)
    if status_filter:
        q = q.filter(AgentExecution.status == status_filter)
    runs = q.order_by(AgentExecution.started_at.desc(), AgentExecution.execution_order.asc()).limit(200).all()

    inc_map = {
        i.id: i.incident_code
        for i in db.query(Incident).filter(Incident.tenant_id == tid).all()
    }
    inv_map = {
        inv.id: {"status": inv.status, "llm_mode": inv.llm_mode, "llm_model_used": inv.llm_model_used}
        for inv in db.query(Investigation).filter(Investigation.tenant_id == tid).all()
    }

    return [
        {
            "id": r.id,
            "investigation_id": r.investigation_id,
            "investigation_status": inv_map.get(r.investigation_id, {}).get("status"),
            "llm_mode": inv_map.get(r.investigation_id, {}).get("llm_mode"),
            "incident_id": r.incident_id,
            "incident_code": inc_map.get(r.incident_id),
            "agent_name": r.agent_name,
            "responsibility": r.responsibility,
            "execution_order": r.execution_order,
            "status": r.status,
            "input_payload": r.input_payload,
            "output_payload": r.output_payload,
            "error_message": r.error_message,
            "retry_count": r.retry_count,
            "duration_ms": r.duration_ms,
            "started_at": r.started_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in runs
    ]
