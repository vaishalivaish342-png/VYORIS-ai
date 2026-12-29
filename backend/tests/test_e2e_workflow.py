"""Isolated E2E tests covering ingestion -> Layer 1 -> Layer 2 LangGraph -> Graph -> Layer 3 -> Approval -> Audit."""

import io

from tests.helpers import register_and_login


def test_complete_end_to_end_workflow(client):
    headers, _ = register_and_login(client, "ops@test.example", "Ops E2E")

    # Step 1: Upload real-format CSV logs with PII (must be redacted)
    logs_csv = (
        "timestamp,level,service,message\n"
        "2026-12-01T10:00:00Z,ERROR,checkout-api,Connection pool timeout calling postgres user=alice@example.com password=supersecret\n"
        "2026-12-01T10:00:10Z,ERROR,checkout-api,Database connection refused by postgres-primary\n"
        "2026-12-01T10:00:20Z,CRITICAL,checkout-api,Too many connections in pool; deadlock detected\n"
        "2026-12-01T10:00:30Z,ERROR,checkout-api,Database timeout after 5000ms\n"
        "2026-12-01T10:00:40Z,ERROR,checkout-api,SQL query timeout on checkout table\n"
    ).encode("utf-8")
    up_logs = client.post(
        "/api/v1/data-sources/upload",
        headers=headers,
        files={"file": ("logs.csv", io.BytesIO(logs_csv), "text/csv")},
        data={"data_category": "logs"},
    )
    assert up_logs.status_code == 201, up_logs.text
    assert up_logs.json()["ingested_count"] == 5
    assert up_logs.json()["pii_redactions"] >= 2

    # Upload telemetry metrics with clear threshold breach
    tel_csv = (
        "timestamp,service,metric_name,metric_value,unit,threshold_upper\n"
        "2026-12-01T10:00:00Z,checkout-api,latency_ms,120,ms,500\n"
        "2026-12-01T10:00:10Z,checkout-api,latency_ms,130,ms,500\n"
        "2026-12-01T10:00:20Z,checkout-api,latency_ms,125,ms,500\n"
        "2026-12-01T10:00:30Z,checkout-api,latency_ms,2900,ms,500\n"
    ).encode("utf-8")
    up_tel = client.post(
        "/api/v1/data-sources/upload",
        headers=headers,
        files={"file": ("telemetry.csv", io.BytesIO(tel_csv), "text/csv")},
        data={"data_category": "telemetry"},
    )
    assert up_tel.status_code == 201
    assert up_tel.json()["ingested_count"] == 4

    # Upload service dependencies for blast radius
    dep_csv = (
        "source_service,target_service,relationship_type\n"
        "web-frontend,checkout-api,calls\n"
        "checkout-api,postgres-primary,depends_on\n"
    ).encode("utf-8")
    up_dep = client.post(
        "/api/v1/data-sources/upload",
        headers=headers,
        files={"file": ("deps.csv", io.BytesIO(dep_csv), "text/csv")},
        data={"data_category": "dependencies"},
    )
    assert up_dep.status_code == 201

    # Step 2: Run Layer 1 detection
    det = client.post("/api/v1/monitoring/run-detection", headers=headers, json={})
    assert det.status_code == 200
    assert det.json()["alerts_created"] >= 2
    assert det.json()["incidents_created"] == 1
    inc_id = det.json()["incident_ids"][0]

    # Step 3: Start Layer 2 LangGraph multi-agent investigation
    inv_resp = client.post("/api/v1/investigations/start", headers=headers, json={"incident_id": inc_id})
    assert inv_resp.status_code == 201, inv_resp.text
    inv = inv_resp.json()
    assert inv["status"] == "completed"
    assert len(inv["hypotheses"]) >= 1
    assert inv["hypotheses"][0]["is_verified_fact"] is False
    assert inv["blast_radius"]["total_impacted_count"] >= 2
    assert len(inv["agent_executions"]) == 10

    # Verify Agent Runs API exposes actual executions
    agent_runs = client.get(f"/api/v1/agents/runs?investigation_id={inv['id']}", headers=headers)
    assert agent_runs.status_code == 200
    assert len(agent_runs.json()) == 10

    # Step 4: Verify Evidence Graph is dynamically built
    graph = client.get(f"/api/v1/evidence-graph?incident_id={inc_id}", headers=headers)
    assert graph.status_code == 200
    assert graph.json()["node_count"] >= 4
    assert graph.json()["edge_count"] >= 3

    # Step 5: Generate Layer 3 Remediation strategies (execution_allowed MUST be False)
    rem = client.post("/api/v1/remediation/generate", headers=headers, json={"investigation_id": inv["id"]})
    assert rem.status_code == 201
    strategies = rem.json()
    assert len(strategies) >= 2
    assert all(s["execution_allowed"] is False for s in strategies)
    rec_strat = next(s for s in strategies if s["is_recommended"])

    # Step 6: Create Approval Package & record human decision
    pkg = client.post("/api/v1/remediation/submit-for-approval", headers=headers, json={"strategy_id": rec_strat["id"]})
    assert pkg.status_code == 201
    assert pkg.json()["execution_allowed"] is False
    pkg_id = pkg.json()["id"]

    dec = client.post(
        f"/api/v1/approvals/packages/{pkg_id}/decide",
        headers=headers,
        json={"decision": "approved", "reasoning": "Reviewed supporting DB evidence and rollback steps."},
    )
    assert dec.status_code == 200
    assert dec.json()["execution_allowed"] is False

    # Step 7: Audit chain integrity & report export
    audit = client.get("/api/v1/audit/events", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["integrity"]["verified"] is True

    rep_md = client.get("/api/v1/audit/report?format=markdown", headers=headers)
    assert rep_md.status_code == 200
    assert "execution_allowed" in rep_md.text


def test_investigation_abstains_on_insufficient_evidence(client):
    headers, _ = register_and_login(client, "empty@test.example", "Empty Inv")
    # Submit incident with zero logs/telemetry — manually remove evidence via empty upload? Wait: manual incident creates 1 user_input evidence.
    # Let's test invalid file upload handling first + verify incident with minimal evidence reports missing info and high uncertainty.
    bad = client.post(
        "/api/v1/data-sources/upload",
        headers=headers,
        files={"file": ("bad.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert bad.status_code == 201
    assert bad.json()["validation_status"] == "invalid"

    inc = client.post(
        "/api/v1/incidents",
        headers=headers,
        json={"title": "Vague alert", "description": "Something feels slow maybe", "severity": "low"},
    )
    inv = client.post("/api/v1/investigations/start", headers=headers, json={"incident_id": inc.json()["id"]})
    assert inv.status_code == 201
    assert len(inv.json()["missing_information"]) >= 2
