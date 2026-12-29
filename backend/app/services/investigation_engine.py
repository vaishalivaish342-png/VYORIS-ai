"""Layer 2 — Genuine Multi-Agent Investigation Engine orchestrated with LangGraph."""

import re
import time
from collections import Counter
from typing import Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.core.security import sanitize_for_llm
from app.models.audit import TenantConfig
from app.models.auth import User
from app.models.base import utcnow
from app.models.incident import Evidence, Incident, IncidentEvent
from app.models.ingestion import LogEntry, TelemetryPoint
from app.models.investigation import AgentExecution, Hypothesis, Investigation
from app.services.audit_service import create_notification, record_audit_event
from app.services.graph_service import compute_blast_radius
from app.services.llm_client import call_llm_json, resolve_llm_config
from app.services.rag_service import retrieve_evidence_for_incident


class InvestigationState(TypedDict, total=False):
    incident_id: str
    tenant_id: str
    incident_data: dict[str, Any]
    understanding: dict[str, Any]
    log_analysis: dict[str, Any]
    metric_analysis: dict[str, Any]
    evidence: list[dict[str, Any]]
    dependency_analysis: dict[str, Any]
    hypotheses: list[dict[str, Any]]
    evaluated_hypotheses: list[dict[str, Any]]
    counterfactuals: dict[str, Any]
    blast_radius: dict[str, Any]
    timeline: list[dict[str, Any]]
    facts: list[str]
    assumptions: list[str]
    missing_information: list[str]
    abstained: bool
    abstain_reason: Optional[str]
    overall_confidence: Optional[float]
    uncertainty_note: str
    summary: str
    llm_mode: str
    llm_model_used: Optional[str]
    llm_status: str
    run_log_agent: bool
    run_metric_agent: bool


_ERROR_SIGNATURES = [
    ("memory_exhaustion", "Memory Exhaustion / OOM", ["oom", "out of memory", "memory", "heap", "killed process", "gc overhead", "ram"]),
    ("cpu_saturation", "CPU Saturation / Throttling", ["cpu", "throttl", "load average", "starvation", "high utilization"]),
    ("timeout_latency", "Upstream Timeout / Latency Spike", ["timeout", "timed out", "deadline exceeded", "latency", "slow query", "p99"]),
    ("db_connectivity", "Database / Connection Pool Failure", ["connection pool", "too many connections", "deadlock", "sql", "database", "postgres", "mysql", "refused", "econnrefused"]),
    ("network_failure", "Network / DNS / TLS Failure", ["dns", "tls", "ssl", "certificate", "reset by peer", "network", "unreachable", "502", "503", "504"]),
    ("storage_exhaustion", "Disk / Storage Exhaustion", ["disk full", "no space left", "inode", "storage", "disk"]),
    ("app_exception", "Unhandled Application Exception / Crash", ["exception", "traceback", "nullpointer", "panic", "segfault", "fatal", "crash", "500"]),
    ("auth_failure", "Authentication / Authorization Failure", ["401", "403", "unauthorized", "forbidden", "invalid token", "permission denied"]),
]


def _record_agent_step(
    db: Session,
    tenant_id: str,
    investigation_id: str,
    incident_id: str,
    agent_name: str,
    responsibility: str,
    order: int,
    input_payload: dict[str, Any],
    fn,
) -> tuple[dict[str, Any], AgentExecution]:
    started = utcnow()
    t0 = time.perf_counter()
    exec_rec = AgentExecution(
        tenant_id=tenant_id,
        investigation_id=investigation_id,
        incident_id=incident_id,
        agent_name=agent_name,
        responsibility=responsibility,
        execution_order=order,
        status="running",
        input_payload=input_payload,
        started_at=started,
    )
    db.add(exec_rec)
    db.flush()
    try:
        output = fn()
        duration_ms = int((time.perf_counter() - t0) * 1000)
        exec_rec.status = output.pop("_agent_status", "completed")
        exec_rec.output_payload = output
        exec_rec.duration_ms = duration_ms
        exec_rec.completed_at = utcnow()
        db.flush()
        return output, exec_rec
    except Exception as exc:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        exec_rec.status = "failed"
        exec_rec.error_message = str(exc)
        exec_rec.duration_ms = duration_ms
        exec_rec.completed_at = utcnow()
        db.flush()
        raise


def run_investigation(
    db: Session,
    tenant_id: str,
    incident: Incident,
    user: User,
) -> Investigation:
    """Execute the genuine LangGraph multi-agent investigation workflow on real DB records."""
    llm_cfg = resolve_llm_config(db, tenant_id)
    tenant_cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == tenant_id).first()
    guard_enabled = True if tenant_cfg is None else tenant_cfg.prompt_injection_guard_enabled

    investigation = Investigation(
        tenant_id=tenant_id,
        incident_id=incident.id,
        status="running",
        initiated_by=user.id,
        llm_mode="llm_assisted" if llm_cfg.is_configured else "deterministic_only",
        llm_model_used=llm_cfg.model if llm_cfg.is_configured else None,
        llm_status="pending",
        started_at=utcnow(),
    )
    db.add(investigation)
    db.flush()

    prev_status = incident.status
    if incident.status not in {"investigating"}:
        incident.status = "investigating"
        db.add(
            IncidentEvent(
                tenant_id=tenant_id,
                incident_id=incident.id,
                from_status=prev_status,
                to_status="investigating",
                actor_id=user.id,
                actor_name=user.full_name,
                note=f"Layer 2 LangGraph investigation {investigation.id[:8]} initiated.",
            )
        )
    db.flush()

    affected = incident.affected_services or []
    order_counter = {"n": 0}

    def next_order() -> int:
        order_counter["n"] += 1
        return order_counter["n"]

    # Check what real signal types exist to avoid running unnecessary agents
    log_q = db.query(LogEntry).filter(LogEntry.tenant_id == tenant_id)
    tel_q = db.query(TelemetryPoint).filter(TelemetryPoint.tenant_id == tenant_id)
    if affected:
        log_q = log_q.filter(LogEntry.service_name.in_(affected))
        tel_q = tel_q.filter(TelemetryPoint.service_name.in_(affected))
    has_logs = log_q.first() is not None
    has_telemetry = tel_q.first() is not None

    # ---- Agent Node Functions ----
    def incident_understanding_node(state: InvestigationState) -> dict[str, Any]:
        inc_data = state["incident_data"]

        def _work():
            safe_desc = inc_data["description"]
            inj_flag = False
            if guard_enabled:
                safe_desc, inj_flag = sanitize_for_llm(safe_desc, max_chars=2500)
            keywords = sorted(
                {w.lower() for w in re.findall(r"[A-Za-z0-9_]{4,}", f"{inc_data['title']} {safe_desc}") if w.lower() not in {"with", "from", "that", "this", "have", "were", "detected", "layer", "incident", "service"}}
            )[:20]
            return {
                "incident_code": inc_data["incident_code"],
                "severity": inc_data["severity"],
                "classification": inc_data["classification"],
                "affected_services": inc_data["affected_services"],
                "extracted_keywords": keywords,
                "prompt_injection_flagged": inj_flag,
                "available_signal_types": {
                    "has_logs": has_logs,
                    "has_telemetry": has_telemetry,
                },
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Incident Understanding Agent",
            "Parses incident metadata, affected services, severity, keywords, and flags untrusted content.",
            next_order(),
            {"incident_code": inc_data["incident_code"], "severity": inc_data["severity"]},
            _work,
        )
        return {"understanding": out, "run_log_agent": has_logs, "run_metric_agent": has_telemetry}

    def evidence_retrieval_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            items = retrieve_evidence_for_incident(db, tenant_id, incident, top_k=25)
            return {
                "evidence_count": len(items),
                "source_breakdown": dict(Counter(i["source_type"] for i in items)),
                "top_evidence_codes": [i["evidence_code"] for i in items[:10]],
                "items": items,
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Evidence Retrieval Agent",
            "Performs TF-IDF RAG retrieval over persisted logs, telemetry, alerts, and user inputs.",
            next_order(),
            {"incident_id": incident.id, "top_k": 25},
            _work,
        )
        return {"evidence": out["items"]}

    def log_analysis_node(state: InvestigationState) -> dict[str, Any]:
        if not state.get("run_log_agent"):
            _record_agent_step(
                db, tenant_id, investigation.id, incident.id,
                "Log Analysis Agent",
                "Analyses persisted log entries for error patterns, frequencies, and first/last occurrences.",
                next_order(),
                {"affected_services": affected},
                lambda: {"_agent_status": "skipped", "reason": "No log records available for affected services."},
            )
            return {"log_analysis": {"available": False, "reason": "No log records available for affected services."}}

        def _work():
            entries = log_q.order_by(LogEntry.timestamp.asc().nullslast()).limit(500).all()
            level_counts = dict(Counter(e.level for e in entries))
            err_entries = [e for e in entries if e.level in {"ERROR", "CRITICAL", "FATAL"}]
            code_counts = dict(Counter(e.error_code for e in entries if e.error_code))
            svc_counts = dict(Counter(e.service_name for e in err_entries))
            sig_hits: dict[str, int] = {}
            for sig_key, _label, kws in _ERROR_SIGNATURES:
                hits = sum(1 for e in err_entries if any(k in e.message.lower() for k in kws))
                if hits:
                    sig_hits[sig_key] = hits
            ts_list = [e.timestamp.isoformat() for e in err_entries if e.timestamp]
            return {
                "available": True,
                "total_logs_scanned": len(entries),
                "error_log_count": len(err_entries),
                "level_distribution": level_counts,
                "error_codes": code_counts,
                "errors_by_service": svc_counts,
                "pattern_matches": sig_hits,
                "first_error_at": ts_list[0] if ts_list else None,
                "last_error_at": ts_list[-1] if ts_list else None,
                "sample_errors": [
                    {"id": e.id, "service": e.service_name, "level": e.level, "message": e.message[:220], "timestamp": e.timestamp.isoformat() if e.timestamp else None}
                    for e in err_entries[:8]
                ],
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Log Analysis Agent",
            "Analyses persisted log entries for error patterns, frequencies, and first/last occurrences.",
            next_order(),
            {"affected_services": affected},
            _work,
        )
        return {"log_analysis": out}

    def metric_analysis_node(state: InvestigationState) -> dict[str, Any]:
        if not state.get("run_metric_agent"):
            _record_agent_step(
                db, tenant_id, investigation.id, incident.id,
                "Metric Analysis Agent",
                "Analyses persisted telemetry points for threshold breaches, spikes, and statistical outliers.",
                next_order(),
                {"affected_services": affected},
                lambda: {"_agent_status": "skipped", "reason": "No telemetry points available for affected services."},
            )
            return {"metric_analysis": {"available": False, "reason": "No telemetry points available for affected services."}}

        def _work():
            pts = tel_q.order_by(TelemetryPoint.timestamp.asc().nullslast()).limit(500).all()
            anomalies = [p for p in pts if p.is_anomaly]
            by_metric: dict[str, list[float]] = {}
            for p in pts:
                by_metric.setdefault(f"{p.service_name}:{p.metric_name}", []).append(p.metric_value)
            stats = {
                k: {
                    "count": len(v),
                    "min": round(min(v), 3),
                    "max": round(max(v), 3),
                    "mean": round(sum(v) / len(v), 3),
                }
                for k, v in by_metric.items()
            }
            return {
                "available": True,
                "total_points_scanned": len(pts),
                "anomalous_point_count": len(anomalies),
                "metric_summaries": stats,
                "top_anomalies": [
                    {
                        "id": p.id,
                        "service": p.service_name,
                        "metric": p.metric_name,
                        "value": p.metric_value,
                        "unit": p.unit,
                        "threshold_upper": p.threshold_upper,
                        "anomaly_score": p.anomaly_score,
                        "timestamp": p.timestamp.isoformat() if p.timestamp else None,
                    }
                    for p in sorted(anomalies, key=lambda x: x.anomaly_score or 0.0, reverse=True)[:10]
                ],
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Metric Analysis Agent",
            "Analyses persisted telemetry points for threshold breaches, spikes, and statistical outliers.",
            next_order(),
            {"affected_services": affected},
            _work,
        )
        return {"metric_analysis": out}

    def dependency_agent_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            blast = compute_blast_radius(db, tenant_id, affected)
            return blast

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Service Dependency Agent",
            "Traces upstream and downstream service relationships from persisted dependency topology.",
            next_order(),
            {"root_services": affected},
            _work,
        )
        return {"dependency_analysis": out}

    def hypothesis_generation_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            ev_items = state.get("evidence", [])
            log_an = state.get("log_analysis", {})
            met_an = state.get("metric_analysis", {})
            inc_data = state["incident_data"]

            if not ev_items:
                return {
                    "hypotheses": [],
                    "missing_evidence": [
                        "No logs, telemetry points, or structured evidence records are linked to this incident.",
                        "Upload logs or telemetry files in Data Sources to enable evidence-backed hypothesis generation.",
                    ],
                }

            generated: list[dict[str, Any]] = []
            # Score every known failure signature strictly against actual evidence text
            for sig_key, sig_label, kws in _ERROR_SIGNATURES:
                supporting = []
                contradicting = []
                svc_counter: Counter = Counter()
                for ev in ev_items:
                    text = f"{ev['observation_summary']} {ev['content']}".lower()
                    if any(k in text for k in kws):
                        supporting.append(ev["evidence_id"])
                        if ev.get("service_name"):
                            svc_counter[ev["service_name"]] += 1
                    elif ev["source_type"] == "telemetry" and "anomalous" not in ev["observation_summary"].lower() and any(k in text for k in kws[:2]):
                        contradicting.append(ev["evidence_id"])

                if supporting:
                    suspected_svc = svc_counter.most_common(1)[0][0] if svc_counter else (affected[0] if affected else None)
                    generated.append(
                        {
                            "title": f"{sig_label}{f' on {suspected_svc}' if suspected_svc else ''}",
                            "category": sig_key,
                            "suspected_service": suspected_svc,
                            "description": (
                                f"Grounded hypothesis generated from {len(supporting)} matching evidence item(s)"
                                f"{f' pointing to {suspected_svc}' if suspected_svc else ''}. "
                                f"Requires human verification before operational action."
                            ),
                            "supporting_evidence_ids": supporting,
                            "contradicting_evidence_ids": contradicting,
                        }
                    )

            # Fallback hypothesis directly referencing the anomalous telemetry or logs if no signature matched
            if not generated and ev_items:
                top_ev = ev_items[:5]
                suspected = top_ev[0].get("service_name") or (affected[0] if affected else None)
                generated.append(
                    {
                        "title": f"Unclassified operational anomaly{f' on {suspected}' if suspected else ''}",
                        "category": "unclassified_anomaly",
                        "suspected_service": suspected,
                        "description": (
                            f"Available evidence ({len(top_ev)} item(s)) indicates an anomaly but does not match "
                            f"a specific known failure pattern. Additional logs/metrics are recommended."
                        ),
                        "supporting_evidence_ids": [e["evidence_id"] for e in top_ev],
                        "contradicting_evidence_ids": [],
                    }
                )

            missing: list[str] = []
            if not log_an.get("available"):
                missing.append("No log entries found for the affected service(s).")
            if not met_an.get("available"):
                missing.append("No telemetry metrics found for the affected service(s).")
            if not state.get("dependency_analysis", {}).get("has_dependency_data"):
                missing.append("No service dependency topology uploaded; multi-hop impact is unknown.")
            if not inc_data.get("occurred_at"):
                missing.append("Exact incident occurrence timestamp was not provided.")

            return {
                "hypotheses": generated[:5],
                "missing_evidence": missing,
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Root Cause Hypothesis Agent",
            "Generates competing root cause hypotheses strictly grounded in retrieved evidence IDs.",
            next_order(),
            {"evidence_count": len(state.get("evidence", []))},
            _work,
        )
        return {"hypotheses": out["hypotheses"], "missing_information": out["missing_evidence"]}

    def hypothesis_evaluation_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            hyps = state.get("hypotheses", [])
            ev_map = {e["evidence_id"]: e for e in state.get("evidence", [])}
            total_ev = max(len(ev_map), 1)
            evaluated: list[dict[str, Any]] = []

            for h in hyps:
                sup_ids = h["supporting_evidence_ids"]
                con_ids = h["contradicting_evidence_ids"]
                source_types = {ev_map[eid]["source_type"] for eid in sup_ids if eid in ev_map}
                # Confidence formula transparently derived from real evidence coverage & diversity
                coverage = len(sup_ids) / total_ev
                diversity_bonus = 0.15 * min(len(source_types) - 1, 2) if len(source_types) > 1 else 0.0
                contradiction_penalty = 0.12 * len(con_ids)
                raw_conf = min(0.92, max(0.15, 0.25 + 0.5 * coverage + diversity_bonus - contradiction_penalty))
                # Cap confidence when missing either logs or telemetry
                if not state.get("log_analysis", {}).get("available") or not state.get("metric_analysis", {}).get("available"):
                    raw_conf = min(raw_conf, 0.72)

                unc_level = "low" if raw_conf >= 0.7 else ("medium" if raw_conf >= 0.45 else "high")
                evaluated.append(
                    {
                        **h,
                        "confidence_score": round(raw_conf, 3),
                        "uncertainty_level": unc_level,
                        "supporting_source_types": sorted(source_types),
                        "reasoning": (
                            f"Supported by {len(sup_ids)}/{len(ev_map)} evidence item(s) across "
                            f"{', '.join(sorted(source_types)) or 'single source'} "
                            f"with {len(con_ids)} contradicting signal(s)."
                        ),
                        "is_verified_fact": False,
                    }
                )

            evaluated.sort(key=lambda x: x["confidence_score"], reverse=True)
            for idx, item in enumerate(evaluated, start=1):
                item["rank"] = idx
                if item["confidence_score"] < 0.35:
                    item["status"] = "weak"
                elif idx == 1:
                    item["status"] = "leading"
                elif item["confidence_score"] >= 0.45:
                    item["status"] = "plausible"
                else:
                    item["status"] = "weak"

            return {"ranked_hypotheses": evaluated}

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Hypothesis Evaluation Agent",
            "Runs a transparent hypothesis tournament scoring evidence coverage, source diversity, and contradictions.",
            next_order(),
            {"candidate_count": len(state.get("hypotheses", []))},
            _work,
        )
        return {"evaluated_hypotheses": out["ranked_hypotheses"]}

    def counterfactual_verification_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            eval_hyps = state.get("evaluated_hypotheses", [])
            dep = state.get("dependency_analysis", {})
            checks: list[dict[str, Any]] = []
            for h in eval_hyps:
                sup_n = len(h["supporting_evidence_ids"])
                has_multi_modal = len(h.get("supporting_source_types", [])) >= 2
                missing_for_h = []
                if "log" not in h.get("supporting_source_types", []):
                    missing_for_h.append("Corroborating error logs for the suspected mechanism.")
                if "telemetry" not in h.get("supporting_source_types", []):
                    missing_for_h.append("Corroborating anomalous telemetry metric trend.")
                if not dep.get("has_dependency_data"):
                    missing_for_h.append("Service dependency graph confirming propagation path.")

                assessment = (
                    f"If '{h['title']}' were NOT the cause, we would expect no clustered signals in "
                    f"{', '.join(h.get('supporting_source_types', [])) or 'observed inputs'}. "
                    f"Currently {sup_n} supporting item(s) exist"
                    f"{' across multiple modalities (stronger signal)' if has_multi_modal else ' from a single modality (weaker signal; alternative causes cannot be ruled out)'}."
                )
                checks.append(
                    {
                        "rank": h["rank"],
                        "title": h["title"],
                        "counterfactual_assessment": assessment,
                        "missing_evidence": missing_for_h,
                        "could_be_symptom": h["category"] in {"timeout_latency", "app_exception"} and dep.get("upstream_dependencies"),
                    }
                )
            return {"checks": checks}

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Counterfactual Verification Agent",
            "Tests whether each hypothesis could be a downstream symptom and lists missing corroborating evidence.",
            next_order(),
            {"hypothesis_count": len(state.get("evaluated_hypotheses", []))},
            _work,
        )
        return {"counterfactuals": out}

    def blast_radius_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            dep = state.get("dependency_analysis", {})
            lead_svcs = list(affected)
            eval_hyps = state.get("evaluated_hypotheses", [])
            if eval_hyps and eval_hyps[0].get("suspected_service") and eval_hyps[0]["suspected_service"] not in lead_svcs:
                lead_svcs.append(eval_hyps[0]["suspected_service"])
            blast = compute_blast_radius(db, tenant_id, lead_svcs)
            total = blast["total_impacted_count"]
            severity_band = "critical" if total >= 5 else ("high" if total >= 3 else ("medium" if total >= 2 else "localized"))
            return {**blast, "impact_band": severity_band, "dependency_graph_present": dep.get("has_dependency_data", False)}

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Blast Radius Agent",
            "Calculates multi-hop impacted services and impact band from actual dependency topology.",
            next_order(),
            {"affected_services": affected},
            _work,
        )
        return {"blast_radius": out}

    def summary_agent_node(state: InvestigationState) -> dict[str, Any]:
        def _work():
            ev_items = state.get("evidence", [])
            eval_hyps = state.get("evaluated_hypotheses", [])
            missing = state.get("missing_information", [])
            blast = state.get("blast_radius", {})

            # Chronological timeline from actual observed timestamps
            timeline_events = []
            for ev in ev_items:
                if ev.get("observed_at"):
                    timeline_events.append(
                        {
                            "timestamp": ev["observed_at"],
                            "source_type": ev["source_type"],
                            "evidence_code": ev["evidence_code"],
                            "service": ev.get("service_name"),
                            "summary": ev["observation_summary"],
                        }
                    )
            timeline_events.sort(key=lambda x: x["timestamp"])

            facts = [
                f"{e['evidence_code']} ({e['source_type']}"
                + (f" · {e['service_name']}" if e.get("service_name") else "")
                + f"): {e['observation_summary']}"
                for e in ev_items[:12]
            ]
            assumptions = [
                "All hypotheses are AI/algorithmic interpretations of observed signals and are NOT verified root causes until confirmed by a human engineer.",
                "Absence of evidence in missing modalities (logs/metrics/dependencies) does not prove absence of fault.",
            ]

            abstained = len(ev_items) == 0 or (len(eval_hyps) > 0 and eval_hyps[0]["confidence_score"] < 0.35 and len(ev_items) < 2)
            abstain_reason = None
            if len(ev_items) == 0:
                abstain_reason = "Insufficient information to identify the root cause: zero evidence records are linked to this incident."
            elif abstained:
                abstain_reason = "Insufficient corroborating evidence to form a reliable root cause conclusion."

            overall_conf = None if abstained else (eval_hyps[0]["confidence_score"] if eval_hyps else None)
            uncertainty_note = (
                "High uncertainty — no definitive conclusion reached."
                if abstained
                else f"Confidence capped at {overall_conf:.2f} based on available evidence coverage; {len(missing)} information gap(s) remain."
            )

            # Optional real LLM synthesis if configured (NEVER fakes LLM output)
            llm_mode = "deterministic_only"
            llm_model_used = None
            llm_status = "No external LLM configured; summary synthesized deterministically from verified DB evidence."
            llm_summary_text: Optional[str] = None

            if llm_cfg.is_configured and not abstained:
                sys_prompt = (
                    "You are EvidenceGraph AI's Investigation Summary Agent. "
                    "Use ONLY the provided evidence facts. Separate facts, hypotheses, and uncertainty. "
                    "Never invent evidence IDs, services, or root causes. Never suggest automatic execution. "
                    "Return strict JSON: {\"summary\": string, \"uncertainty_note\": string}."
                )
                safe_facts = [sanitize_for_llm(f, 300)[0] for f in facts[:10]]
                user_prompt = (
                    f"Incident: {incident.incident_code} — {incident.title}\n"
                    f"Severity: {incident.severity}\n"
                    f"Verified Facts:\n" + "\n".join(f"- {f}" for f in safe_facts) + "\n"
                    f"Top Hypotheses: {[{k: h[k] for k in ('rank','title','confidence_score','status')} for h in eval_hyps[:3]]}\n"
                    f"Missing Information: {missing}"
                )
                parsed, err = call_llm_json(llm_cfg, sys_prompt, user_prompt)
                if parsed and isinstance(parsed.get("summary"), str):
                    llm_summary_text = parsed["summary"]
                    if isinstance(parsed.get("uncertainty_note"), str):
                        uncertainty_note = parsed["uncertainty_note"]
                    llm_mode = "llm_assisted"
                    llm_model_used = llm_cfg.model
                    llm_status = f"LLM synthesis completed via {llm_cfg.model}."
                else:
                    llm_status = f"LLM unavailable — preserved deterministic evidence-grounded analysis. Error: {err}"

            if abstained:
                summary_text = abstain_reason or "Insufficient evidence to conclude root cause."
            elif llm_summary_text:
                summary_text = llm_summary_text
            else:
                lead = eval_hyps[0]
                summary_text = (
                    f"Investigated {incident.incident_code} across {len(ev_items)} grounded evidence item(s). "
                    f"Leading hypothesis (NOT a verified fact): {lead['title']} "
                    f"(confidence {lead['confidence_score']:.2f}, uncertainty: {lead['uncertainty_level']}). "
                    f"Estimated blast radius: {blast.get('total_impacted_count', len(affected))} service(s) "
                    f"({blast.get('impact_band', 'localized')})."
                )

            return {
                "summary": summary_text,
                "abstained": abstained,
                "abstain_reason": abstain_reason,
                "overall_confidence": overall_conf,
                "uncertainty_note": uncertainty_note,
                "facts": facts,
                "assumptions": assumptions,
                "timeline": timeline_events,
                "llm_mode": llm_mode,
                "llm_model_used": llm_model_used,
                "llm_status": llm_status,
            }

        out, _ = _record_agent_step(
            db, tenant_id, investigation.id, incident.id,
            "Investigation Summary Agent",
            "Synthesizes facts, hypotheses, timeline, uncertainty, abstention decision, and optional LLM summary.",
            next_order(),
            {"evidence_count": len(state.get("evidence", [])), "hypotheses_count": len(state.get("evaluated_hypotheses", []))},
            _work,
        )
        return out

    # ---- Assemble Real LangGraph StateGraph ----
    builder = StateGraph(InvestigationState)
    builder.add_node("understand", incident_understanding_node)
    builder.add_node("retrieve_evidence", evidence_retrieval_node)
    builder.add_node("analyze_logs", log_analysis_node)
    builder.add_node("analyze_metrics", metric_analysis_node)
    builder.add_node("analyze_dependencies", dependency_agent_node)
    builder.add_node("generate_hypotheses", hypothesis_generation_node)
    builder.add_node("evaluate_hypotheses", hypothesis_evaluation_node)
    builder.add_node("counterfactual", counterfactual_verification_node)
    builder.add_node("blast_radius", blast_radius_node)
    builder.add_node("summarize", summary_agent_node)

    builder.add_edge(START, "understand")
    builder.add_edge("understand", "retrieve_evidence")
    builder.add_edge("retrieve_evidence", "analyze_logs")
    builder.add_edge("analyze_logs", "analyze_metrics")
    builder.add_edge("analyze_metrics", "analyze_dependencies")
    builder.add_edge("analyze_dependencies", "generate_hypotheses")
    builder.add_edge("generate_hypotheses", "evaluate_hypotheses")
    builder.add_edge("evaluate_hypotheses", "counterfactual")
    builder.add_edge("counterfactual", "blast_radius")
    builder.add_edge("blast_radius", "summarize")
    builder.add_edge("summarize", END)

    graph = builder.compile()

    initial_state: InvestigationState = {
        "incident_id": incident.id,
        "tenant_id": tenant_id,
        "incident_data": {
            "incident_code": incident.incident_code,
            "title": incident.title,
            "description": incident.description,
            "severity": incident.severity,
            "classification": incident.classification,
            "affected_services": affected,
            "occurred_at": incident.occurred_at.isoformat() if incident.occurred_at else None,
        },
    }

    try:
        final_state = graph.invoke(initial_state)
    except Exception as exc:
        investigation.status = "failed"
        investigation.error_message = str(exc)
        investigation.completed_at = utcnow()
        db.commit()
        raise

    # Persist Hypotheses and counterfactuals
    cf_by_rank = {c["rank"]: c for c in final_state.get("counterfactuals", {}).get("checks", [])}
    for h in final_state.get("evaluated_hypotheses", []):
        cf = cf_by_rank.get(h["rank"], {})
        db.add(
            Hypothesis(
                tenant_id=tenant_id,
                investigation_id=investigation.id,
                title=h["title"][:255],
                description=h["description"],
                category=h.get("category"),
                suspected_service=h.get("suspected_service"),
                status="insufficient_evidence" if final_state.get("abstained") else h["status"],
                rank=h["rank"],
                confidence_score=h["confidence_score"],
                uncertainty_level=h["uncertainty_level"],
                supporting_evidence_ids=h.get("supporting_evidence_ids", []),
                contradicting_evidence_ids=h.get("contradicting_evidence_ids", []),
                counterfactual_assessment=cf.get("counterfactual_assessment"),
                missing_evidence=cf.get("missing_evidence", []),
                reasoning=h.get("reasoning"),
                is_verified_fact=False,
            )
        )

    abstained = bool(final_state.get("abstained", False))
    investigation.status = "abstained" if abstained else "completed"
    investigation.incident_understanding = final_state.get("understanding")
    investigation.log_analysis = final_state.get("log_analysis")
    investigation.metric_analysis = final_state.get("metric_analysis")
    investigation.dependency_analysis = final_state.get("dependency_analysis")
    investigation.blast_radius = final_state.get("blast_radius")
    investigation.timeline = final_state.get("timeline")
    investigation.missing_information = final_state.get("missing_information")
    investigation.facts = final_state.get("facts")
    investigation.assumptions = final_state.get("assumptions")
    investigation.summary = final_state.get("summary")
    investigation.abstained = abstained
    investigation.abstain_reason = final_state.get("abstain_reason")
    investigation.overall_confidence = final_state.get("overall_confidence")
    investigation.uncertainty_note = final_state.get("uncertainty_note")
    investigation.llm_mode = final_state.get("llm_mode", "deterministic_only")
    investigation.llm_model_used = final_state.get("llm_model_used")
    investigation.llm_status = final_state.get("llm_status")
    investigation.completed_at = utcnow()

    incident.confidence_score = investigation.overall_confidence
    new_inc_status = "diagnosed" if not abstained else "investigating"
    old_status = incident.status
    incident.status = new_inc_status
    db.add(
        IncidentEvent(
            tenant_id=tenant_id,
            incident_id=incident.id,
            from_status=old_status,
            to_status=new_inc_status,
            actor_id=user.id,
            actor_name=user.full_name,
            note=f"Investigation completed ({investigation.status}). {investigation.summary[:240] if investigation.summary else ''}",
        )
    )

    record_audit_event(
        db, tenant_id, "investigation_completed", "investigation",
        f"Layer 2 LangGraph investigation {investigation.status} for {incident.incident_code} (confidence={investigation.overall_confidence}).",
        resource_id=investigation.id, actor=user,
        details={"incident_id": incident.id, "llm_mode": investigation.llm_mode, "abstained": abstained},
    )
    create_notification(
        db, tenant_id,
        title=f"Investigation {investigation.status}: {incident.incident_code}",
        message=investigation.summary[:200] if investigation.summary else "Investigation finished.",
        level="info" if not abstained else "warning",
        link_path=f"/investigation?incidentId={incident.id}",
    )
    db.commit()
    db.refresh(investigation)
    return investigation
