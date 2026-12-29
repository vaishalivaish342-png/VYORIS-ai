from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app.models.incident import Evidence, Incident
from app.models.ingestion import LogEntry, TelemetryPoint


def retrieve_evidence_for_incident(
    db: Session,
    tenant_id: str,
    incident: Incident,
    top_k: int = 20,
) -> list[dict[str, Any]]:
    """Retrieve and rank genuine persisted Evidence, Logs, and Telemetry via TF-IDF cosine similarity."""
    existing_evidence = (
        db.query(Evidence)
        .filter(Evidence.tenant_id == tenant_id, Evidence.incident_id == incident.id)
        .all()
    )

    candidates: list[dict[str, Any]] = []
    seen_refs: set[tuple[str, str | None]] = set()

    for ev in existing_evidence:
        seen_refs.add((ev.source_type, ev.source_ref_id))
        candidates.append(
            {
                "evidence_id": ev.id,
                "evidence_code": ev.evidence_code,
                "source_type": ev.source_type,
                "source_name": ev.source_name,
                "service_name": ev.service_name,
                "observed_at": ev.observed_at.isoformat() if ev.observed_at else None,
                "content": ev.content,
                "observation_summary": ev.observation_summary,
                "fact_type": ev.fact_type,
                "base_relevance": ev.relevance_score or 0.7,
            }
        )

    # Also attach matching logs & anomalous telemetry from affected services if not already Evidence rows
    affected = set(incident.affected_services or [])
    ev_seq = len(existing_evidence) + 1

    log_q = db.query(LogEntry).filter(LogEntry.tenant_id == tenant_id)
    tel_q = db.query(TelemetryPoint).filter(TelemetryPoint.tenant_id == tenant_id)
    if affected:
        log_q = log_q.filter(LogEntry.service_name.in_(list(affected)))
        tel_q = tel_q.filter(TelemetryPoint.service_name.in_(list(affected)))

    for lg in log_q.order_by(LogEntry.timestamp.desc().nullslast()).limit(40).all():
        if ("log", lg.id) in seen_refs:
            continue
        if lg.level in {"ERROR", "CRITICAL", "FATAL", "WARN"} or not existing_evidence:
            ev = Evidence(
                tenant_id=tenant_id,
                incident_id=incident.id,
                evidence_code=f"EV-{incident.incident_code}-{ev_seq:03d}",
                source_type="log",
                source_ref_id=lg.id,
                source_name=f"log:{lg.service_name}",
                service_name=lg.service_name,
                observed_at=lg.timestamp,
                content=lg.message,
                observation_summary=f"[{lg.level}] {lg.message[:200]}",
                fact_type="fact",
                relevance_score=0.85 if lg.level in {"ERROR", "CRITICAL", "FATAL"} else 0.55,
            )
            db.add(ev)
            db.flush()
            ev_seq += 1
            seen_refs.add(("log", lg.id))
            candidates.append(
                {
                    "evidence_id": ev.id,
                    "evidence_code": ev.evidence_code,
                    "source_type": ev.source_type,
                    "source_name": ev.source_name,
                    "service_name": ev.service_name,
                    "observed_at": ev.observed_at.isoformat() if ev.observed_at else None,
                    "content": ev.content,
                    "observation_summary": ev.observation_summary,
                    "fact_type": ev.fact_type,
                    "base_relevance": ev.relevance_score or 0.6,
                }
            )

    for tp in tel_q.order_by(TelemetryPoint.timestamp.desc().nullslast()).limit(40).all():
        if ("telemetry", tp.id) in seen_refs:
            continue
        if tp.is_anomaly or not existing_evidence:
            ev = Evidence(
                tenant_id=tenant_id,
                incident_id=incident.id,
                evidence_code=f"EV-{incident.incident_code}-{ev_seq:03d}",
                source_type="telemetry",
                source_ref_id=tp.id,
                source_name=f"telemetry:{tp.service_name}:{tp.metric_name}",
                service_name=tp.service_name,
                observed_at=tp.timestamp,
                content=f"{tp.metric_name}={tp.metric_value}{(' ' + tp.unit) if tp.unit else ''} (upper={tp.threshold_upper}, lower={tp.threshold_lower}, anomaly={tp.is_anomaly}, score={tp.anomaly_score})",
                observation_summary=f"{tp.metric_name}={tp.metric_value} ({'anomalous' if tp.is_anomaly else 'normal'})",
                fact_type="fact",
                relevance_score=0.9 if tp.is_anomaly else 0.5,
            )
            db.add(ev)
            db.flush()
            ev_seq += 1
            seen_refs.add(("telemetry", tp.id))
            candidates.append(
                {
                    "evidence_id": ev.id,
                    "evidence_code": ev.evidence_code,
                    "source_type": ev.source_type,
                    "source_name": ev.source_name,
                    "service_name": ev.service_name,
                    "observed_at": ev.observed_at.isoformat() if ev.observed_at else None,
                    "content": ev.content,
                    "observation_summary": ev.observation_summary,
                    "fact_type": ev.fact_type,
                    "base_relevance": ev.relevance_score or 0.5,
                }
            )

    if not candidates:
        return []

    query = f"{incident.title} {incident.description} {incident.classification} {' '.join(affected)}"
    corpus = [f"{c['observation_summary']} {c['content']} {c['service_name'] or ''}" for c in candidates]
    try:
        vec = TfidfVectorizer(stop_words="english", max_features=2000)
        tfidf = vec.fit_transform([query] + corpus)
        sims = cosine_similarity(tfidf[0:1], tfidf[1:]).flatten()
    except Exception:
        sims = [0.0] * len(candidates)

    for item, sim in zip(candidates, sims):
        item["similarity_score"] = round(float(sim), 4)
        item["combined_score"] = round(float(0.55 * item["base_relevance"] + 0.45 * sim), 4)

    candidates.sort(key=lambda x: x["combined_score"], reverse=True)
    return candidates[:top_k]
