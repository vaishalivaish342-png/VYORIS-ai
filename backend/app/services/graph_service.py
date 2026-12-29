from collections import defaultdict, deque
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.incident import Evidence, Incident
from app.models.ingestion import LogEntry, Service, ServiceDependency, TelemetryPoint
from app.models.investigation import Hypothesis, Investigation
from app.models.remediation import RemediationStrategy


def compute_blast_radius(
    db: Session,
    tenant_id: str,
    root_services: list[str],
) -> dict[str, Any]:
    """Compute genuine upstream/downstream dependency propagation via BFS on persisted ServiceDependency edges."""
    services = db.query(Service).filter(Service.tenant_id == tenant_id).all()
    svc_by_id = {s.id: s for s in services}
    svc_by_name = {s.name: s for s in services}

    deps = db.query(ServiceDependency).filter(ServiceDependency.tenant_id == tenant_id).all()
    if not deps:
        return {
            "has_dependency_data": False,
            "root_services": root_services,
            "impacted_downstream": [],
            "upstream_dependencies": [],
            "total_impacted_count": len(root_services),
            "propagation_paths": [],
            "note": "No service dependency edges have been uploaded. Upload a dependencies CSV/JSON file in Data Sources to compute multi-hop blast radius.",
        }

    # source depends_on target => if target fails, source is impacted downstream
    reverse_adj: dict[str, list[tuple[str, str]]] = defaultdict(list)
    forward_adj: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for d in deps:
        src = svc_by_id.get(d.source_service_id)
        tgt = svc_by_id.get(d.target_service_id)
        if src and tgt:
            forward_adj[src.name].append((tgt.name, d.relationship_type))
            reverse_adj[tgt.name].append((src.name, d.relationship_type))

    visited_down = set(root_services)
    queue = deque([(s, [s], 0) for s in root_services if s in svc_by_name])
    impacted: list[dict[str, Any]] = []
    paths: list[list[str]] = []

    while queue:
        curr, path, depth = queue.popleft()
        for nxt, rel in reverse_adj.get(curr, []):
            if nxt not in visited_down:
                visited_down.add(nxt)
                new_path = path + [nxt]
                impacted.append({"service": nxt, "hop_distance": depth + 1, "relationship": rel})
                paths.append(new_path)
                queue.append((nxt, new_path, depth + 1))

    upstream = []
    seen_up = set(root_services)
    for rs in root_services:
        for tgt, rel in forward_adj.get(rs, []):
            if tgt not in seen_up:
                seen_up.add(tgt)
                upstream.append({"service": tgt, "relationship": rel})

    return {
        "has_dependency_data": True,
        "root_services": root_services,
        "impacted_downstream": impacted,
        "upstream_dependencies": upstream,
        "total_impacted_count": len(visited_down),
        "propagation_paths": paths,
        "note": f"Computed across {len(deps)} persisted dependency edge(s).",
    }


def build_evidence_graph(
    db: Session,
    tenant_id: str,
    incident_id: Optional[str] = None,
) -> dict[str, Any]:
    """Dynamically construct Evidence Graph nodes and edges strictly from persisted DB records."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_keys: set[tuple[str, str, str]] = set()

    def add_node(node_id: str, node_type: str, label: str, meta: dict[str, Any]) -> None:
        if node_id not in nodes:
            nodes[node_id] = {"id": node_id, "type": node_type, "label": label, "metadata": meta}

    def add_edge(src: str, tgt: str, label: str, edge_type: str = "relates_to") -> None:
        key = (src, tgt, label)
        if src in nodes and tgt in nodes and key not in edge_keys:
            edge_keys.add(key)
            edges.append({"id": f"{src}->{tgt}:{label}", "source": src, "target": tgt, "label": label, "type": edge_type})

    inc_q = db.query(Incident).filter(Incident.tenant_id == tenant_id)
    if incident_id:
        inc_q = inc_q.filter(Incident.id == incident_id)
    incidents = inc_q.order_by(Incident.created_at.desc()).limit(20).all()

    services = db.query(Service).filter(Service.tenant_id == tenant_id).all()
    svc_by_id = {s.id: s for s in services}
    svc_by_name = {s.name: s for s in services}

    for inc in incidents:
        inc_nid = f"incident:{inc.id}"
        add_node(
            inc_nid, "incident", inc.incident_code,
            {"id": inc.id, "title": inc.title, "severity": inc.severity, "status": inc.status, "classification": inc.classification},
        )

        for svc_name in inc.affected_services or []:
            svc_obj = svc_by_name.get(svc_name)
            svc_nid = f"service:{svc_name}"
            add_node(
                svc_nid, "service", svc_name,
                {"health_status": svc_obj.health_status if svc_obj else "unknown", "health_score": svc_obj.health_score if svc_obj else None},
            )
            add_edge(inc_nid, svc_nid, "affects", "affects")

        evs = db.query(Evidence).filter(Evidence.tenant_id == tenant_id, Evidence.incident_id == inc.id).limit(40).all()
        for ev in evs:
            ev_nid = f"evidence:{ev.id}"
            add_node(
                ev_nid, "evidence", ev.evidence_code,
                {
                    "id": ev.id,
                    "source_type": ev.source_type,
                    "source_name": ev.source_name,
                    "fact_type": ev.fact_type,
                    "summary": ev.observation_summary,
                    "observed_at": ev.observed_at.isoformat() if ev.observed_at else None,
                },
            )
            add_edge(ev_nid, inc_nid, "evidence_for", "evidence")
            if ev.service_name:
                svc_nid = f"service:{ev.service_name}"
                add_node(svc_nid, "service", ev.service_name, {"health_status": svc_by_name[ev.service_name].health_status if ev.service_name in svc_by_name else "unknown"})
                add_edge(svc_nid, ev_nid, f"emits_{ev.source_type}", ev.source_type)

        inv = (
            db.query(Investigation)
            .filter(Investigation.tenant_id == tenant_id, Investigation.incident_id == inc.id)
            .order_by(Investigation.created_at.desc())
            .first()
        )
        if inv:
            hyps = db.query(Hypothesis).filter(Hypothesis.investigation_id == inv.id).order_by(Hypothesis.rank.asc()).all()
            for h in hyps:
                h_nid = f"hypothesis:{h.id}"
                h_type = "root_cause" if h.status == "leading" and not inv.abstained else "hypothesis"
                add_node(
                    h_nid, h_type, f"H{h.rank}: {h.title[:48]}",
                    {
                        "id": h.id,
                        "full_title": h.title,
                        "status": h.status,
                        "confidence": h.confidence_score,
                        "uncertainty": h.uncertainty_level,
                        "is_verified_fact": h.is_verified_fact,
                        "suspected_service": h.suspected_service,
                    },
                )
                add_edge(inc_nid, h_nid, "investigated_as", "hypothesis")
                for eid in h.supporting_evidence_ids or []:
                    add_edge(f"evidence:{eid}", h_nid, "supports", "supports")
                for eid in h.contradicting_evidence_ids or []:
                    add_edge(f"evidence:{eid}", h_nid, "contradicts", "contradicts")
                if h.suspected_service:
                    add_edge(h_nid, f"service:{h.suspected_service}", "points_to", "dependency")

        strats = (
            db.query(RemediationStrategy)
            .filter(RemediationStrategy.tenant_id == tenant_id, RemediationStrategy.incident_id == inc.id)
            .all()
        )
        for st in strats:
            st_nid = f"remediation:{st.id}"
            add_node(
                st_nid, "remediation", st.title[:48],
                {
                    "id": st.id,
                    "strategy_type": st.strategy_type,
                    "is_recommended": st.is_recommended,
                    "inherent_risk_score": st.inherent_risk_score,
                    "residual_risk_score": st.residual_risk_score,
                    "execution_allowed": st.execution_allowed,
                },
            )
            if st.hypothesis_id:
                add_edge(f"hypothesis:{st.hypothesis_id}", st_nid, "addressed_by", "remediation")
            else:
                add_edge(inc_nid, st_nid, "remediation_option", "remediation")

    # Add persisted service dependencies
    deps = db.query(ServiceDependency).filter(ServiceDependency.tenant_id == tenant_id).all()
    for d in deps:
        src = svc_by_id.get(d.source_service_id)
        tgt = svc_by_id.get(d.target_service_id)
        if not src or not tgt:
            continue
        if incident_id:
            if f"service:{src.name}" not in nodes and f"service:{tgt.name}" not in nodes:
                continue
        add_node(f"service:{src.name}", "service", src.name, {"health_status": src.health_status})
        add_node(f"service:{tgt.name}", "service", tgt.name, {"health_status": tgt.health_status})
        add_edge(f"service:{src.name}", f"service:{tgt.name}", d.relationship_type, "dependency")

    root_svcs = incidents[0].affected_services if (incident_id and incidents) else []
    blast = compute_blast_radius(db, tenant_id, root_svcs) if root_svcs else None

    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "blast_radius": blast,
    }
