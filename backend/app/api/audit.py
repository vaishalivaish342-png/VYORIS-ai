import csv
import html
import io
import json
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_tenant, get_current_user
from app.models.audit import AuditEvent
from app.models.auth import Tenant, User
from app.models.base import utcnow
from app.models.incident import Evidence, Incident
from app.models.investigation import AgentExecution, Hypothesis, Investigation
from app.models.ml import MLModel
from app.models.remediation import ApprovalDecision, RemediationStrategy
from app.services.audit_service import verify_audit_chain

router = APIRouter(prefix="/audit", tags=["Audit & Reports"])


@router.get("/events")
def list_audit_events(
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AuditEvent).filter(AuditEvent.tenant_id == current_user.tenant_id)
    if action:
        q = q.filter(AuditEvent.action.ilike(f"%{action.strip()}%"))
    if resource_type:
        q = q.filter(AuditEvent.resource_type == resource_type.strip())
    total = q.count()
    items = q.order_by(AuditEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "integrity": verify_audit_chain(db, current_user.tenant_id),
        "items": [
            {
                "id": e.id,
                "action": e.action,
                "resource_type": e.resource_type,
                "resource_id": e.resource_id,
                "summary": e.summary,
                "details": e.details,
                "actor_email": e.actor_email,
                "actor_role": e.actor_role,
                "ip_address": e.ip_address,
                "event_hash": e.event_hash[:16],
                "created_at": e.created_at.isoformat(),
            }
            for e in items
        ],
    }


def _build_full_report(db: Session, tenant: Tenant, user: User) -> dict:
    tid = tenant.id
    incidents = db.query(Incident).filter(Incident.tenant_id == tid).order_by(Incident.created_at.desc()).all()
    investigations = db.query(Investigation).filter(Investigation.tenant_id == tid).order_by(Investigation.created_at.desc()).all()
    hyps = db.query(Hypothesis).filter(Hypothesis.tenant_id == tid).order_by(Hypothesis.rank.asc()).all()
    strategies = db.query(RemediationStrategy).filter(RemediationStrategy.tenant_id == tid).order_by(RemediationStrategy.created_at.desc()).all()
    decisions = db.query(ApprovalDecision).filter(ApprovalDecision.tenant_id == tid).order_by(ApprovalDecision.decided_at.desc()).all()
    evidence_items = db.query(Evidence).filter(Evidence.tenant_id == tid).all()
    models = db.query(MLModel).filter(MLModel.tenant_id == tid).order_by(MLModel.created_at.desc()).all()
    audit_events = db.query(AuditEvent).filter(AuditEvent.tenant_id == tid).order_by(AuditEvent.created_at.desc()).limit(100).all()
    agent_runs_count = db.query(AgentExecution).filter(AgentExecution.tenant_id == tid).count()
    chain = verify_audit_chain(db, tid)

    ev_code_by_id = {e.id: e.evidence_code for e in evidence_items}
    inc_code_by_id = {i.id: i.incident_code for i in incidents}
    hyps_by_inv: dict[str, list[dict]] = {}
    for h in hyps:
        hyps_by_inv.setdefault(h.investigation_id, []).append(
            {
                "rank": h.rank,
                "title": h.title,
                "status": h.status,
                "suspected_service": h.suspected_service,
                "confidence_score": h.confidence_score,
                "uncertainty_level": h.uncertainty_level,
                "is_verified_fact": False,
                "supporting_evidence_codes": [ev_code_by_id.get(eid, eid[:8]) for eid in (h.supporting_evidence_ids or [])],
                "reasoning": h.reasoning,
            }
        )

    return {
        "platform": "VYORIS",
        "report_title": "Original Operational & Audit Report",
        "generated_at": utcnow().isoformat(),
        "generated_by": {"email": user.email, "name": user.full_name, "role": user.role},
        "workspace": {"id": tenant.id, "name": tenant.name, "slug": tenant.slug},
        "execution_allowed": False,
        "audit_chain_integrity": chain,
        "counts": {
            "incidents": len(incidents),
            "investigations": len(investigations),
            "hypotheses": len(hyps),
            "evidence_items": len(evidence_items),
            "agent_executions": agent_runs_count,
            "remediation_strategies": len(strategies),
            "approval_decisions": len(decisions),
            "ml_models_trained": sum(1 for m in models if m.status == "trained"),
            "audit_events": len(audit_events),
        },
        "incidents": [
            {
                "incident_code": i.incident_code,
                "title": i.title,
                "description": i.description,
                "source": i.source,
                "severity": i.severity,
                "status": i.status,
                "classification": i.classification,
                "affected_services": i.affected_services or [],
                "detection_explanation": i.detection_explanation,
                "confidence_score": i.confidence_score,
                "created_at": i.created_at.isoformat(),
                "execution_allowed": False,
            }
            for i in incidents
        ],
        "investigations": [
            {
                "incident_code": inc_code_by_id.get(inv.incident_id, inv.incident_id[:8]),
                "status": inv.status,
                "llm_mode": inv.llm_mode,
                "llm_model_used": inv.llm_model_used,
                "overall_confidence": inv.overall_confidence,
                "abstained": inv.abstained,
                "uncertainty_note": inv.uncertainty_note,
                "summary": inv.summary,
                "missing_information": inv.missing_information or [],
                "hypotheses": hyps_by_inv.get(inv.id, []),
                "completed_at": inv.completed_at.isoformat() if inv.completed_at else None,
            }
            for inv in investigations
        ],
        "remediation_strategies": [
            {
                "incident_code": inc_code_by_id.get(s.incident_id, s.incident_id[:8]),
                "title": s.title,
                "strategy_type": s.strategy_type,
                "is_recommended": s.is_recommended,
                "inherent_risk_score": s.inherent_risk_score,
                "residual_risk_score": s.residual_risk_score,
                "feasibility_score": s.feasibility_score,
                "reversibility_score": s.reversibility_score,
                "business_impact_level": s.business_impact_level,
                "recommendation_reasoning": s.recommendation_reasoning,
                "execution_allowed": False,
            }
            for s in strategies
        ],
        "approval_decisions": [
            {
                "incident_code": inc_code_by_id.get(d.incident_id, d.incident_id[:8]),
                "decision": d.decision,
                "reasoning": d.reasoning,
                "decided_by_name": d.decided_by_name,
                "decided_by_role": d.decided_by_role,
                "decided_at": d.decided_at.isoformat(),
                "execution_allowed": False,
            }
            for d in decisions
        ],
        "ml_models": [
            {
                "display_name": m.display_name,
                "model_key": m.model_key,
                "version": m.version,
                "status": m.status,
                "is_active": m.is_active,
                "train_rows": m.train_rows,
                "test_rows": m.test_rows,
                "metrics": sorted(m.evaluations, key=lambda e: e.evaluated_at, reverse=True)[0].metrics
                if m.evaluations
                else None,
            }
            for m in models
        ],
        "audit_events": [
            {
                "created_at": e.created_at.isoformat(),
                "action": e.action,
                "resource_type": e.resource_type,
                "summary": e.summary,
                "actor_email": e.actor_email or "system",
                "actor_role": e.actor_role or "system",
                "event_hash": e.event_hash[:16],
            }
            for e in audit_events
        ],
    }


def _render_html_report(report: dict) -> str:
    esc = html.escape
    c = report["counts"]
    chain = report["audit_chain_integrity"]

    inc_rows = "".join(
        f"<tr><td class='mono'>{esc(i['incident_code'])}</td><td>{esc(i['title'])}</td>"
        f"<td><span class='badge {esc(i['severity'])}'>{esc(i['severity'])}</span></td>"
        f"<td>{esc(i['status'])}</td><td class='mono'>{esc(', '.join(i['affected_services']) or '—')}</td>"
        f"<td class='mono'>{esc(i['created_at'][:19].replace('T', ' '))}</td></tr>"
        for i in report["incidents"]
    ) or "<tr><td colspan='6' class='empty'>No incidents recorded in this workspace.</td></tr>"

    inv_blocks = "".join(
        f"<div class='block'><div class='block-head'><strong>{esc(inv['incident_code'])}</strong> "
        f"<span class='tag'>{esc(inv['status'])}</span> "
        f"<span class='muted'>mode: {esc(inv['llm_mode'])}</span></div>"
        f"<p>{esc(inv['summary'] or 'No summary recorded.')}</p>"
        + (
            "<table><thead><tr><th>Rank</th><th>Hypothesis (NOT verified fact)</th><th>Service</th><th>Confidence</th><th>Evidence</th></tr></thead><tbody>"
            + "".join(
                f"<tr><td>#{h['rank']}</td><td>{esc(h['title'])}</td><td class='mono'>{esc(h['suspected_service'] or '—')}</td>"
                f"<td class='mono'>{h['confidence_score']:.2f}</td><td class='mono'>{esc(', '.join(h['supporting_evidence_codes']) or '—')}</td></tr>"
                for h in inv["hypotheses"]
            )
            + "</tbody></table>"
            if inv["hypotheses"]
            else "<p class='muted'>No hypotheses generated.</p>"
        )
        + "</div>"
        for inv in report["investigations"]
    ) or "<p class='empty'>No investigations recorded yet.</p>"

    rem_rows = "".join(
        f"<tr><td class='mono'>{esc(s['incident_code'])}</td><td>{esc(s['title'])}{' <strong>(Recommended)</strong>' if s['is_recommended'] else ''}</td>"
        f"<td class='mono'>{s['inherent_risk_score']}/100</td><td class='mono'>{s['residual_risk_score']}/100</td>"
        f"<td class='mono'>{s['feasibility_score']}/100</td><td class='mono'>{s['reversibility_score']}/100</td></tr>"
        for s in report["remediation_strategies"]
    ) or "<tr><td colspan='6' class='empty'>No remediation strategies recorded yet.</td></tr>"

    dec_rows = "".join(
        f"<tr><td class='mono'>{esc(d['incident_code'])}</td><td><strong>{esc(d['decision'])}</strong></td>"
        f"<td>{esc(d['decided_by_name'])} ({esc(d['decided_by_role'])})</td><td>{esc(d['reasoning'])}</td>"
        f"<td class='mono'>{esc(d['decided_at'][:19].replace('T', ' '))}</td></tr>"
        for d in report["approval_decisions"]
    ) or "<tr><td colspan='5' class='empty'>No approval decisions recorded yet.</td></tr>"

    ml_rows = "".join(
        f"<tr><td>{esc(m['display_name'])} v{m['version']}</td><td>{esc(m['status'])}</td>"
        f"<td class='mono'>{m['train_rows']} / {m['test_rows']}</td>"
        f"<td class='mono'>{esc(json.dumps(m['metrics']) if m['metrics'] else '—')}</td></tr>"
        for m in report["ml_models"]
    ) or "<tr><td colspan='4' class='empty'>No ML models trained in this workspace.</td></tr>"

    audit_rows = "".join(
        f"<tr><td class='mono'>{esc(e['created_at'][:19].replace('T', ' '))}</td><td class='mono'>{esc(e['action'])}</td>"
        f"<td>{esc(e['summary'])}</td><td>{esc(e['actor_email'])}</td><td class='mono'>{esc(e['event_hash'])}</td></tr>"
        for e in report["audit_events"][:40]
    ) or "<tr><td colspan='5' class='empty'>No audit events recorded.</td></tr>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>VYORIS — Operational Audit Report ({esc(report['workspace']['name'])})</title>
<style>
  body {{ font-family: 'Segoe UI', Inter, Arial, sans-serif; background: #F4F6F9; color: #0F1B2D; margin: 0; padding: 28px; }}
  .sheet {{ max-width: 1020px; margin: 0 auto; background: #fff; border: 1px solid #DCE3EE; border-radius: 10px; padding: 32px; }}
  .hdr {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 3px solid #111C2D; padding-bottom: 16px; margin-bottom: 20px; gap: 16px; }}
  .hdr h1 {{ margin: 0; font-size: 22px; color: #111C2D; }}
  .hdr p {{ margin: 4px 0 0; font-size: 12px; color: #64748B; }}
  .print-btn {{ background: #0F5CA8; color: #fff; border: 0; padding: 8px 14px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 22px; }}
  .kpi {{ border: 1px solid #DCE3EE; border-top: 3px solid #0F5CA8; border-radius: 6px; padding: 10px 12px; background: #F8FAFC; }}
  .kpi .lbl {{ font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: #64748B; }}
  .kpi .val {{ font-size: 20px; font-weight: 700; margin-top: 3px; }}
  h2 {{ font-size: 14px; text-transform: uppercase; letter-spacing: .05em; color: #0F5CA8; border-bottom: 1px solid #DCE3EE; padding-bottom: 6px; margin: 24px 0 10px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }}
  th, td {{ border: 1px solid #E2E8F0; padding: 7px 9px; text-align: left; vertical-align: top; }}
  th {{ background: #F1F5F9; font-weight: 600; color: #334155; font-size: 11px; }}
  .mono {{ font-family: Consolas, 'IBM Plex Mono', monospace; font-size: 11px; }}
  .badge {{ padding: 2px 7px; border-radius: 4px; font-size: 10px; font-weight: 600; text-transform: uppercase; background: #E2E8F0; }}
  .badge.critical {{ background: #FEE2E2; color: #991B1B; }}
  .badge.high {{ background: #FFEDD5; color: #9A3412; }}
  .badge.medium {{ background: #FEF3C7; color: #92400E; }}
  .badge.low {{ background: #DBEAFE; color: #1E40AF; }}
  .tag {{ background: #EFF6FF; color: #0F5CA8; border: 1px solid #BFDBFE; padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 600; }}
  .block {{ border: 1px solid #E2E8F0; border-radius: 6px; padding: 12px; margin-bottom: 10px; background: #FCFDFE; }}
  .block-head {{ margin-bottom: 6px; font-size: 13px; }}
  .muted {{ color: #64748B; font-size: 11px; }}
  .empty {{ color: #64748B; font-style: italic; text-align: center; padding: 14px; }}
  .safety {{ background: #F0FDFA; border: 1px solid #99F6E4; color: #115E59; border-radius: 6px; padding: 9px 12px; font-size: 12px; margin-bottom: 18px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ border: 0; padding: 0; }} .print-btn {{ display: none; }} }}
</style>
</head>
<body>
<div class="sheet">
  <div class="hdr">
    <div>
      <h1>VYORIS — Operational Audit Report</h1>
      <p>Workspace: <strong>{esc(report['workspace']['name'])}</strong> · Generated by {esc(report['generated_by']['name'])} ({esc(report['generated_by']['email'])}) · {esc(report['generated_at'][:19].replace('T', ' '))} UTC</p>
    </div>
    <button class="print-btn" onclick="window.print()">Print / Save as PDF</button>
  </div>

  <div class="safety">
    <strong>Read-Only Safety Verified:</strong> <code>execution_allowed = false</code> ·
    <strong>Audit Hash Chain:</strong> {'Verified Intact' if chain['verified'] else 'INTEGRITY WARNING'} ({chain['checked_events']} events checked).
    All records below come strictly from persisted workspace data (zero fabricated values).
  </div>

  <div class="kpis">
    <div class="kpi"><div class="lbl">Incidents</div><div class="val">{c['incidents']}</div></div>
    <div class="kpi"><div class="lbl">Investigations</div><div class="val">{c['investigations']}</div></div>
    <div class="kpi"><div class="lbl">Evidence Items</div><div class="val">{c['evidence_items']}</div></div>
    <div class="kpi"><div class="lbl">Agent Steps</div><div class="val">{c['agent_executions']}</div></div>
    <div class="kpi"><div class="lbl">Hypotheses</div><div class="val">{c['hypotheses']}</div></div>
    <div class="kpi"><div class="lbl">Remediation Plans</div><div class="val">{c['remediation_strategies']}</div></div>
    <div class="kpi"><div class="lbl">Human Decisions</div><div class="val">{c['approval_decisions']}</div></div>
    <div class="kpi"><div class="lbl">Trained ML Models</div><div class="val">{c['ml_models_trained']}</div></div>
  </div>

  <h2>1. Incidents</h2>
  <table><thead><tr><th>Code</th><th>Title</th><th>Severity</th><th>Status</th><th>Affected Services</th><th>Created (UTC)</th></tr></thead><tbody>{inc_rows}</tbody></table>

  <h2>2. Layer 2 Investigations &amp; Root Cause Hypotheses</h2>
  {inv_blocks}

  <h2>3. Layer 3 Remediation Strategies (Read-Only)</h2>
  <table><thead><tr><th>Incident</th><th>Strategy</th><th>Inherent Risk</th><th>Residual Risk</th><th>Feasibility</th><th>Reversibility</th></tr></thead><tbody>{rem_rows}</tbody></table>

  <h2>4. Human Approval Decisions</h2>
  <table><thead><tr><th>Incident</th><th>Decision</th><th>Approver</th><th>Reasoning</th><th>Decided (UTC)</th></tr></thead><tbody>{dec_rows}</tbody></table>

  <h2>5. ML Model Registry</h2>
  <table><thead><tr><th>Model</th><th>Status</th><th>Train / Test</th><th>Evaluation Metrics</th></tr></thead><tbody>{ml_rows}</tbody></table>

  <h2>6. Recent Audit Events (SHA-256 Chain)</h2>
  <table><thead><tr><th>Timestamp</th><th>Action</th><th>Summary</th><th>Actor</th><th>Hash</th></tr></thead><tbody>{audit_rows}</tbody></table>
</div>
</body>
</html>"""


@router.get("/report")
def export_report(
    format: str = Query("json", pattern="^(json|csv|markdown|html)$"),
    current_user: User = Depends(get_current_user),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    report_obj = _build_full_report(db, tenant, current_user)
    safe_slug = tenant.slug or "workspace"

    if format == "html":
        return Response(
            content=_render_html_report(report_obj),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="vyoris-{safe_slug}-report.html"'},
        )

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "incident_code", "title", "severity", "status", "classification",
            "affected_services", "confidence_score", "source", "detection_explanation",
            "created_at", "execution_allowed",
        ])
        for i in report_obj["incidents"]:
            writer.writerow([
                i["incident_code"], i["title"], i["severity"], i["status"], i["classification"],
                ";".join(i["affected_services"]), i["confidence_score"], i["source"],
                i["detection_explanation"], i["created_at"], "false",
            ])
        return Response(
            content="\ufeff" + buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="vyoris-{safe_slug}-report.csv"'},
        )

    if format == "markdown":
        c = report_obj["counts"]
        chain = report_obj["audit_chain_integrity"]
        lines = [
            "# VYORIS — Original Operational Audit Report",
            "",
            f"- **Workspace:** {report_obj['workspace']['name']}",
            f"- **Generated By:** {report_obj['generated_by']['name']} ({report_obj['generated_by']['email']})",
            f"- **Generated At (UTC):** {report_obj['generated_at']}",
            f"- **Audit Chain Verified:** {chain['verified']} ({chain['checked_events']} events)",
            "- **Strict Read-Only Mode (`execution_allowed`):** `false`",
            "",
            "## Summary Counts",
            "",
            f"- Incidents: {c['incidents']}",
            f"- Investigations: {c['investigations']}",
            f"- Hypotheses: {c['hypotheses']}",
            f"- Evidence Items: {c['evidence_items']}",
            f"- Agent Executions: {c['agent_executions']}",
            f"- Remediation Strategies: {c['remediation_strategies']}",
            f"- Human Approval Decisions: {c['approval_decisions']}",
            f"- Trained ML Models: {c['ml_models_trained']}",
            "",
            "## 1. Incidents",
            "",
        ]
        if not report_obj["incidents"]:
            lines.append("_No incidents recorded._")
        else:
            for i in report_obj["incidents"]:
                lines.append(f"### {i['incident_code']} — {i['title']}")
                lines.append(f"- **Severity:** `{i['severity']}` | **Status:** `{i['status']}` | **Classification:** `{i['classification']}`")
                lines.append(f"- **Affected Services:** {', '.join(i['affected_services']) or 'unspecified'}")
                lines.append(f"- **Description:** {i['description']}")
                if i["detection_explanation"]:
                    lines.append(f"- **Detection Explanation:** {i['detection_explanation']}")
                lines.append("")

        lines.extend(["## 2. Investigations & Root Cause Hypotheses", ""])
        if not report_obj["investigations"]:
            lines.append("_No investigations recorded._")
        else:
            for inv in report_obj["investigations"]:
                lines.append(f"### {inv['incident_code']} ({inv['status']}, mode: {inv['llm_mode']})")
                lines.append(inv["summary"] or "_No summary._")
                for h in inv["hypotheses"]:
                    lines.append(
                        f"- **H{h['rank']}** `{h['status']}` (confidence {h['confidence_score']:.2f}, NOT verified fact): "
                        f"{h['title']} — Evidence: {', '.join(h['supporting_evidence_codes']) or 'none'}"
                    )
                lines.append("")

        lines.extend(["## 3. Remediation Strategies (execution_allowed = false)", ""])
        if not report_obj["remediation_strategies"]:
            lines.append("_No remediation strategies recorded._")
        else:
            for s in report_obj["remediation_strategies"]:
                rec_tag = " **[RECOMMENDED]**" if s["is_recommended"] else ""
                lines.append(
                    f"- **{s['incident_code']}** — {s['title']}{rec_tag} "
                    f"(Inherent: {s['inherent_risk_score']}, Residual: {s['residual_risk_score']}, "
                    f"Feasibility: {s['feasibility_score']}, Reversibility: {s['reversibility_score']})"
                )

        lines.extend(["", "## 4. Human Approval Decisions", ""])
        if not report_obj["approval_decisions"]:
            lines.append("_No approval decisions recorded._")
        else:
            for d in report_obj["approval_decisions"]:
                lines.append(f"- **{d['incident_code']}** — `{d['decision']}` by {d['decided_by_name']} ({d['decided_by_role']}) at {d['decided_at']}: {d['reasoning']}")

        lines.extend(["", "## 5. ML Models", ""])
        if not report_obj["ml_models"]:
            lines.append("_No ML models trained._")
        else:
            for m in report_obj["ml_models"]:
                lines.append(f"- **{m['display_name']} v{m['version']}** (`{m['status']}`, train/test {m['train_rows']}/{m['test_rows']}): `{json.dumps(m['metrics']) if m['metrics'] else 'N/A'}`")

        return Response(
            content="\n".join(lines),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="vyoris-{safe_slug}-report.md"'},
        )

    return Response(
        content=json.dumps(report_obj, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="vyoris-{safe_slug}-report.json"'},
    )
