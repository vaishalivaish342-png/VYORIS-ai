"""Layer 3 — Safe Remediation Decision Support & Human Approval Service.

STRICT SAFETY INVARIANT: execution_allowed is ALWAYS False.
No automated infrastructure execution, service restarts, or rollbacks ever occur.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.base import utcnow
from app.models.incident import Incident, IncidentEvent
from app.models.investigation import Hypothesis, Investigation
from app.models.remediation import (
    ApprovalDecision,
    ApprovalPackage,
    RemediationStrategy,
    RiskAssessment,
    RollbackPlan,
    ValidationPlan,
)
from app.services.audit_service import create_notification, record_audit_event


_STRATEGY_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "memory_exhaustion": [
        {
            "title": "Gradual Memory Limit Review & Heap Profiling",
            "strategy_type": "configuration_review",
            "description": "Collect a heap dump / memory profile from the affected service and review container memory limits and leak paths before any capacity change.",
            "action_steps": [
                "Capture non-disruptive memory/heap diagnostics from the affected service.",
                "Compare current memory allocation curves against recent deployments or config changes.",
                "Prepare a staged resource limit adjustment plan for human approval.",
                "Schedule controlled rollout outside peak traffic with active memory alerting.",
            ],
            "inherent_risk_score": 32.0,
            "residual_risk_score": 16.0,
            "feasibility_score": 88.0,
            "reversibility_score": 92.0,
            "business_impact_level": "low",
            "estimated_effort": "1–2 hours (human-led)",
            "expected_recovery_pct": 72,
            "expected_downtime": "None (read-only profiling first)",
        },
        {
            "title": "Controlled Instance Rotation (Staged Traffic Drain)",
            "strategy_type": "containment",
            "description": "Temporarily relieve memory pressure by draining traffic and rotating affected instances one at a time after human sign-off.",
            "action_steps": [
                "Verify redundant healthy instances exist to absorb traffic.",
                "Drain traffic from one impacted instance and capture final diagnostics.",
                "Allow human operator to perform controlled restart outside this platform.",
                "Verify memory plateaus within safe threshold before proceeding.",
            ],
            "inherent_risk_score": 58.0,
            "residual_risk_score": 28.0,
            "feasibility_score": 76.0,
            "reversibility_score": 75.0,
            "business_impact_level": "medium",
            "estimated_effort": "30–60 minutes (human-led)",
            "expected_recovery_pct": 64,
            "expected_downtime": "Minimal if redundant capacity exists",
        },
    ],
    "cpu_saturation": [
        {
            "title": "Horizontal Capacity Scaling Review & Hot-Path Profiling",
            "strategy_type": "capacity_adjustment",
            "description": "Profile CPU-bound code paths while preparing a human-approved temporary horizontal scale-out plan.",
            "action_steps": [
                "Inspect thread/CPU profiles on the affected service to identify hot loops or contention.",
                "Check if a recent traffic surge or retry storm correlates with CPU elevation.",
                "Prepare a temporary replica-count increase proposal for operator approval.",
            ],
            "inherent_risk_score": 35.0,
            "residual_risk_score": 18.0,
            "feasibility_score": 85.0,
            "reversibility_score": 90.0,
            "business_impact_level": "low",
            "estimated_effort": "45–90 minutes (human-led)",
            "expected_recovery_pct": 76,
            "expected_downtime": "None",
        },
        {
            "title": "Rate-Limiting / Backpressure Policy Review",
            "strategy_type": "mitigation",
            "description": "Evaluate temporary ingress rate limits to shed non-critical load and stabilize CPU saturation.",
            "action_steps": [
                "Identify highest-volume caller endpoints from telemetry/logs.",
                "Draft conservative rate-limit thresholds protecting critical user traffic.",
                "Obtain stakeholder approval before changing gateway policies.",
            ],
            "inherent_risk_score": 52.0,
            "residual_risk_score": 24.0,
            "feasibility_score": 74.0,
            "reversibility_score": 88.0,
            "business_impact_level": "medium",
            "estimated_effort": "30–60 minutes (human-led)",
            "expected_recovery_pct": 68,
            "expected_downtime": "Potential throttling of low-priority traffic",
        },
    ],
    "db_connectivity": [
        {
            "title": "Connection Pool & Slow-Query Diagnostics",
            "strategy_type": "configuration_review",
            "description": "Audit database active connections, lock waits, and pool sizing before altering production DB settings.",
            "action_steps": [
                "Inspect active session counts, idle-in-transaction connections, and blocking locks.",
                "Identify queries exceeding latency baselines and verify missing indexes.",
                "Draft pool sizing / timeout adjustments with rollback thresholds.",
            ],
            "inherent_risk_score": 28.0,
            "residual_risk_score": 14.0,
            "feasibility_score": 90.0,
            "reversibility_score": 95.0,
            "business_impact_level": "low",
            "estimated_effort": "45–90 minutes (human-led)",
            "expected_recovery_pct": 78,
            "expected_downtime": "None",
        },
        {
            "title": "Circuit Breaker & Retry-Backoff Stabilization",
            "strategy_type": "mitigation",
            "description": "Prevent cascading connection exhaustion by reviewing exponential backoff and circuit-breaker thresholds on calling services.",
            "action_steps": [
                "Audit client retry counts and timeout settings across dependent services.",
                "Propose bounded exponential backoff with jitter to reduce retry storms.",
                "Stage configuration change in canary environment first.",
            ],
            "inherent_risk_score": 44.0,
            "residual_risk_score": 21.0,
            "feasibility_score": 80.0,
            "reversibility_score": 86.0,
            "business_impact_level": "medium",
            "estimated_effort": "1–3 hours (human-led)",
            "expected_recovery_pct": 70,
            "expected_downtime": "None during canary",
        },
    ],
    "default": [
        {
            "title": "Targeted Diagnostic Collection & Configuration Diff Review",
            "strategy_type": "configuration_review",
            "description": "Perform a read-only comparison of recent configuration, deployment, and dependency changes linked to the leading hypothesis.",
            "action_steps": [
                "Review exact evidence items cited by Layer 2 investigation.",
                "Correlate incident timeline with recent deployments or config updates.",
                "Verify upstream/downstream service health across the blast radius.",
                "Document confirmed findings before selecting a production change.",
            ],
            "inherent_risk_score": 24.0,
            "residual_risk_score": 12.0,
            "feasibility_score": 92.0,
            "reversibility_score": 98.0,
            "business_impact_level": "low",
            "estimated_effort": "30–60 minutes (human-led)",
            "expected_recovery_pct": 60,
            "expected_downtime": "None (read-only)",
        },
        {
            "title": "Staged Rollback Candidate Assessment",
            "strategy_type": "rollback_review",
            "description": "If a recent release correlates with the observed timestamps, prepare a manual rollback checklist for human approval.",
            "action_steps": [
                "Confirm the exact artifact version deployed prior to incident onset.",
                "Check schema/data backward compatibility before considering rollback.",
                "Obtain approver sign-off before executing any rollback outside EvidenceGraph AI.",
            ],
            "inherent_risk_score": 55.0,
            "residual_risk_score": 25.0,
            "feasibility_score": 72.0,
            "reversibility_score": 80.0,
            "business_impact_level": "medium",
            "estimated_effort": "30–90 minutes (human-led)",
            "expected_recovery_pct": 75,
            "expected_downtime": "Brief transition depending on deployment strategy",
        },
    ],
}


def _risk_band(score: float) -> str:
    if score >= 70:
        return "critical"
    if score >= 45:
        return "high"
    if score >= 25:
        return "medium"
    return "low"


def generate_remediation_plan(
    db: Session,
    tenant_id: str,
    incident: Incident,
    investigation: Investigation,
    user: User,
) -> list[RemediationStrategy]:
    """Generate evidence-linked remediation strategies strictly derived from a Layer 2 investigation."""
    if investigation.tenant_id != tenant_id or investigation.incident_id != incident.id:
        raise ValueError("Investigation does not belong to this incident/workspace.")

    # Clear older unapproved strategies for this investigation before regenerating
    existing = (
        db.query(RemediationStrategy)
        .filter(
            RemediationStrategy.tenant_id == tenant_id,
            RemediationStrategy.investigation_id == investigation.id,
        )
        .all()
    )
    if existing:
        return existing

    hypotheses = (
        db.query(Hypothesis)
        .filter(Hypothesis.investigation_id == investigation.id)
        .order_by(Hypothesis.rank.asc())
        .all()
    )
    lead_h = hypotheses[0] if hypotheses else None
    blast_count = (investigation.blast_radius or {}).get("total_impacted_count", len(incident.affected_services or []) or 1)
    blast_multiplier = min(22.0, max(0.0, (blast_count - 1) * 6.0))

    if investigation.abstained or lead_h is None:
        templates = [
            {
                "title": "Gather Missing Evidence & Expand Investigation",
                "strategy_type": "deeper_investigation",
                "description": "Because Layer 2 abstained due to insufficient evidence, do NOT perform production changes yet. Collect missing logs, telemetry, and service dependency mappings first.",
                "action_steps": [
                    "Upload error logs covering the incident window.",
                    "Upload telemetry metrics for all affected services.",
                    "Upload service dependency topology to compute blast radius.",
                    "Re-run Layer 2 investigation once additional evidence is ingested.",
                ],
                "inherent_risk_score": 10.0,
                "residual_risk_score": 5.0,
                "feasibility_score": 96.0,
                "reversibility_score": 100.0,
                "business_impact_level": "low",
                "estimated_effort": "30 minutes",
                "expected_recovery_pct": 0,
                "expected_downtime": "None (read-only)",
            }
        ]
    else:
        cat = lead_h.category or "default"
        templates = _STRATEGY_TEMPLATES.get(cat, _STRATEGY_TEMPLATES["default"])
        # Always include a deeper-investigation conservative option for balanced comparison
        templates = list(templates) + [
            {
                "title": "Defer Action Pending Further Evidence Verification",
                "strategy_type": "deeper_investigation",
                "description": "Hold production modifications while engineers verify contradicting signals and fill missing data modalities reported by Layer 2.",
                "action_steps": [
                    "Review missing information listed in Layer 2 investigation.",
                    "Collect targeted traces/logs for suspected service.",
                    "Re-evaluate hypothesis confidence before approving changes.",
                ],
                "inherent_risk_score": 18.0,
                "residual_risk_score": 15.0,
                "feasibility_score": 95.0,
                "reversibility_score": 100.0,
                "business_impact_level": "low",
                "estimated_effort": "30–60 minutes",
                "expected_recovery_pct": 25,
                "expected_downtime": "Risk of prolonged degradation if incident is active",
            }
        ]

    evidence_ids = lead_h.supporting_evidence_ids if lead_h else []
    created: list[RemediationStrategy] = []

    # Rank strategies deterministically: prefer high feasibility, high reversibility, low residual risk
    scored_templates = []
    for tpl in templates:
        inh = round(min(98.0, tpl["inherent_risk_score"] + blast_multiplier), 1)
        res = round(min(90.0, tpl["residual_risk_score"] + blast_multiplier * 0.45), 1)
        composite = 0.4 * tpl["feasibility_score"] + 0.3 * tpl["reversibility_score"] - 0.3 * res
        scored_templates.append((composite, inh, res, tpl))
    scored_templates.sort(key=lambda x: x[0], reverse=True)

    for idx, (_score, inh, res, tpl) in enumerate(scored_templates):
        is_rec = idx == 0
        reasoning = (
            f"Recommended based on composite score balancing feasibility ({tpl['feasibility_score']}/100), "
            f"reversibility ({tpl['reversibility_score']}/100), and residual risk ({res}/100) "
            f"for {blast_count} impacted service(s). Derived from investigation {investigation.id[:8]}."
            if is_rec
            else f"Alternative option with inherent risk {inh}/100 and residual risk {res}/100. Compare against the recommended strategy before approval."
        )
        unc_note = (
            investigation.uncertainty_note
            or "Assumes current evidence represents the active fault mode; human verification required."
        )

        strat = RemediationStrategy(
            tenant_id=tenant_id,
            incident_id=incident.id,
            investigation_id=investigation.id,
            hypothesis_id=lead_h.id if lead_h else None,
            title=tpl["title"],
            strategy_type=tpl["strategy_type"],
            description=tpl["description"],
            action_steps=tpl["action_steps"],
            linked_evidence_ids=evidence_ids,
            is_recommended=is_rec,
            recommendation_reasoning=reasoning,
            uncertainty_note=unc_note,
            inherent_risk_score=inh,
            residual_risk_score=res,
            feasibility_score=tpl["feasibility_score"],
            reversibility_score=tpl["reversibility_score"],
            business_impact_level=tpl["business_impact_level"],
            estimated_effort=tpl["estimated_effort"],
            what_if_analysis={
                "scenario_label": f"If '{tpl['title']}' is approved and executed manually",
                "projected_risk_reduction_pct": round(((inh - res) / max(inh, 1.0)) * 100.0, 1),
                "qualitative_recovery_outlook": (
                    "Requires evidence collection before estimating recovery."
                    if investigation.abstained
                    else f"Estimated directional stabilization likelihood: {tpl['expected_recovery_pct']}% (decision-support estimate, NOT a guarantee)."
                ),
                "expected_downtime_note": tpl["expected_downtime"],
                "blast_radius_services_considered": blast_count,
                "execution_note": "Platform is strictly read-only. Human executes any approved step outside EvidenceGraph AI.",
            },
            execution_allowed=False,
        )
        db.add(strat)
        db.flush()

        db.add(
            RiskAssessment(
                tenant_id=tenant_id,
                strategy_id=strat.id,
                inherent_risk=_risk_band(inh),
                residual_risk=_risk_band(res),
                blast_radius_impact=f"{blast_count} service(s) within computed blast radius.",
                risk_factors=[
                    {"factor": "Blast radius size", "score": round(blast_multiplier, 1), "note": f"{blast_count} affected/downstream service(s)."},
                    {"factor": "Evidence confidence", "score": round((1.0 - (investigation.overall_confidence or 0.3)) * 100, 1), "note": f"Investigation confidence: {investigation.overall_confidence}"},
                    {"factor": "Reversibility", "score": round(100.0 - tpl["reversibility_score"], 1), "note": f"Reversibility score: {tpl['reversibility_score']}/100"},
                ],
                mitigations=[
                    "Require explicit human approver sign-off in Approval Center.",
                    "Run all pre-checks and capture baseline metrics prior to manual change.",
                    "Maintain active rollback trigger criteria during observation window.",
                ],
                methodology="Deterministic composite scoring of template baseline risk, computed blast radius size, and Layer 2 evidence confidence.",
            )
        )
        db.add(
            ValidationPlan(
                tenant_id=tenant_id,
                strategy_id=strat.id,
                pre_checks=[
                    "Confirm current incident status and active alert count.",
                    "Verify baseline snapshots for affected services and metrics.",
                    "Ensure rollback owner is available and communication channel is open.",
                ],
                post_checks=[
                    "Monitor error-log rate on affected services for sustained reduction.",
                    "Verify anomalous telemetry metrics return within configured thresholds.",
                    "Check downstream services in blast radius for secondary alerts.",
                ],
                success_criteria=[
                    "Zero new critical alerts over the observation window.",
                    "Key telemetry metrics remain within configured upper/lower thresholds.",
                    "Human engineer confirms service behavior matches baseline.",
                ],
                observation_window="30–60 minutes post manual action",
            )
        )
        db.add(
            RollbackPlan(
                tenant_id=tenant_id,
                strategy_id=strat.id,
                trigger_conditions=[
                    "Error log rate increases above pre-action baseline.",
                    "New critical alerts emerge on downstream dependent services.",
                    "Health metrics fail to stabilize within the observation window.",
                ],
                rollback_steps=[
                    "Halt further rollout/change steps immediately (manual operator action).",
                    "Restore previous verified configuration or instance state outside this platform.",
                    "Confirm traffic routing and baseline service connectivity.",
                    "Document rollback outcome in EvidenceGraph AI Audit & Incident notes.",
                ],
                recovery_verification=[
                    "Confirm service returns to pre-change operational baseline.",
                    "Re-ingest post-rollback logs/telemetry to verify stabilization.",
                ],
                estimated_rollback_time="15–30 minutes (human-executed)",
                reversibility_notes=f"Reversibility score {tpl['reversibility_score']}/100. Automated rollback is disabled (execution_allowed=false).",
            )
        )
        created.append(strat)

    record_audit_event(
        db, tenant_id, "remediation_strategies_generated", "remediation",
        f"Generated {len(created)} read-only remediation strategy option(s) for {incident.incident_code} (execution_allowed=false).",
        resource_id=incident.id, actor=user,
        details={"investigation_id": investigation.id, "strategy_count": len(created), "execution_allowed": False},
    )
    db.commit()
    for s in created:
        db.refresh(s)
    return created


def create_approval_package(
    db: Session,
    tenant_id: str,
    strategy: RemediationStrategy,
    user: User,
) -> ApprovalPackage:
    incident = db.query(Incident).filter(Incident.id == strategy.incident_id, Incident.tenant_id == tenant_id).first()
    inv = db.query(Investigation).filter(Investigation.id == strategy.investigation_id, Investigation.tenant_id == tenant_id).first()
    if not incident or not inv:
        raise ValueError("Linked incident or investigation not found.")

    existing = (
        db.query(ApprovalPackage)
        .filter(
            ApprovalPackage.tenant_id == tenant_id,
            ApprovalPackage.strategy_id == strategy.id,
            ApprovalPackage.status == "pending",
        )
        .first()
    )
    if existing:
        return existing

    pkg = ApprovalPackage(
        tenant_id=tenant_id,
        incident_id=incident.id,
        investigation_id=inv.id,
        strategy_id=strategy.id,
        status="pending",
        summary=f"{strategy.title} — {strategy.description}",
        root_cause_summary=inv.summary or "See Layer 2 investigation findings.",
        evidence_refs=strategy.linked_evidence_ids or [],
        risk_summary=f"Inherent risk: {strategy.inherent_risk_score}/100 ({_risk_band(strategy.inherent_risk_score)}), Residual risk: {strategy.residual_risk_score}/100 ({_risk_band(strategy.residual_risk_score)}), Feasibility: {strategy.feasibility_score}/100, Reversibility: {strategy.reversibility_score}/100.",
        validation_summary=f"Pre-checks: {len(strategy.validation_plan.pre_checks) if strategy.validation_plan else 0}, Post-checks: {len(strategy.validation_plan.post_checks) if strategy.validation_plan else 0}. Window: {strategy.validation_plan.observation_window if strategy.validation_plan else 'N/A'}.",
        rollback_summary=f"Estimated rollback: {strategy.rollback_plan.estimated_rollback_time if strategy.rollback_plan else 'N/A'}. Automated execution disabled (execution_allowed=false).",
        execution_allowed=False,
        requested_by=user.id,
    )
    db.add(pkg)
    db.flush()

    old_status = incident.status
    incident.status = "awaiting_approval"
    db.add(
        IncidentEvent(
            tenant_id=tenant_id,
            incident_id=incident.id,
            from_status=old_status,
            to_status="awaiting_approval",
            actor_id=user.id,
            actor_name=user.full_name,
            note=f"Approval package {pkg.id[:8]} submitted for human review (execution_allowed=false).",
        )
    )
    record_audit_event(
        db, tenant_id, "approval_package_created", "approval_package",
        f"Created human approval package for {incident.incident_code}: '{strategy.title}'.",
        resource_id=pkg.id, actor=user,
        details={"incident_id": incident.id, "strategy_id": strategy.id, "execution_allowed": False},
    )
    create_notification(
        db, tenant_id,
        title=f"Approval required: {incident.incident_code}",
        message=f"Strategy '{strategy.title}' awaits human decision.",
        level="warning",
        link_path="/approvals",
    )
    db.commit()
    db.refresh(pkg)
    return pkg


def record_human_decision(
    db: Session,
    tenant_id: str,
    package: ApprovalPackage,
    decision: str,
    reasoning: str,
    user: User,
) -> ApprovalDecision:
    if decision not in {"approved", "rejected", "further_investigation_requested"}:
        raise ValueError("Decision must be 'approved', 'rejected', or 'further_investigation_requested'.")
    if not reasoning.strip():
        raise ValueError("Decision reasoning is mandatory for human oversight auditability.")

    rec = ApprovalDecision(
        tenant_id=tenant_id,
        package_id=package.id,
        incident_id=package.incident_id,
        decision=decision,
        reasoning=reasoning.strip(),
        decided_by=user.id,
        decided_by_name=user.full_name,
        decided_by_role=user.role,
        execution_allowed=False,
        decided_at=utcnow(),
    )
    db.add(rec)
    package.status = decision
    package.execution_allowed = False

    incident = db.query(Incident).filter(Incident.id == package.incident_id, Incident.tenant_id == tenant_id).first()
    if incident:
        old_status = incident.status
        incident.status = "investigating" if decision == "further_investigation_requested" else "decision_recorded"
        db.add(
            IncidentEvent(
                tenant_id=tenant_id,
                incident_id=incident.id,
                from_status=old_status,
                to_status=incident.status,
                actor_id=user.id,
                actor_name=user.full_name,
                note=f"Human decision '{decision}' recorded by {user.full_name} ({user.role}). No automatic execution performed. Reasoning: {reasoning.strip()[:240]}",
            )
        )

    record_audit_event(
        db, tenant_id, f"approval_decision_{decision}", "approval_package",
        f"{user.full_name} ({user.role}) recorded '{decision}' for package {package.id[:8]}. execution_allowed=false.",
        resource_id=package.id, actor=user,
        details={"incident_id": package.incident_id, "decision": decision, "reasoning": reasoning.strip(), "execution_allowed": False},
    )
    create_notification(
        db, tenant_id,
        title=f"Decision recorded: {decision.replace('_', ' ')}",
        message=f"{user.full_name} reviewed package {package.id[:8]}. No automatic action executed.",
        level="success" if decision == "approved" else "info",
        link_path="/approvals",
    )
    db.commit()
    db.refresh(rec)
    return rec
