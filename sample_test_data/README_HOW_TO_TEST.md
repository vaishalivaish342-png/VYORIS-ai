# Sample Test Datasets — EvidenceGraph AI

> **Note:** These files are **standalone user-uploadable test fixtures** placed outside the database. None of them are pre-loaded into EvidenceGraph AI. The app stays completely empty until you upload them yourself.

## Files & Exact Upload Order

| # | File | Where to Upload | Category | Purpose |
|---|------|-----------------|----------|---------|
| 1 | `01_logs_checkout_outage.csv` | **Data Sources → File Upload** | `logs` (or `auto`) | 22 log lines across `checkout-api`, `payment-service`, `postgres-primary`, `api-gateway`, `web-frontend`. Includes 2 synthetic PII strings (`user=...`, `password=...`) so you can verify automatic PII masking. |
| 2 | `02_telemetry_metrics.csv` | **Data Sources → File Upload** | `telemetry` (or `auto`) | 39 telemetry metric rows with baselines and clear threshold breaches (`latency_ms`, `memory_pct`, `db_connections`, `cpu_pct`, `error_rate_pct`). |
| 3 | `03_service_dependencies.csv` | **Data Sources → File Upload** | `dependencies` (or `auto`) | 9 dependency edges enabling multi-hop **Evidence Graph** & **BFS Blast Radius** propagation. |
| 4 | `04_incidents_batch.json` | **Data Sources → File Upload** (or paste into **JSON Input** tab) | `incidents` | 2 ready-made incident records to test JSON ingestion. *(Optional — Layer 1 detection also creates incidents automatically from files 1 & 2!)* |
| 5 | `05_plain_logs.log` | **Data Sources → File Upload** | `logs` | Plain-text `.log` format testing regex parsing and error-burst detection on `inventory-cache`. |
| 6 | `06_ml_training_dataset.csv` | **ML Training Center → Upload Training Dataset** | ML dataset | 120-row labeled dataset supporting **all 4 scikit-learn models** (see below). |

## Complete End-to-End Walkthrough

1. **Create your account** at `http://127.0.0.1:5173/register` (or log in).
2. **Data Sources:** Upload files `01_logs_checkout_outage.csv`, `02_telemetry_metrics.csv`, `03_service_dependencies.csv` (and optionally `05_plain_logs.log`). Check the preview table and `PII redacted` badge.
3. **Monitoring:** Click **Run Layer 1 Detection** → creates real alerts, flags anomalous metrics, updates service health scores, and correlates incidents.
4. **Incidents:** Inspect created incidents (`INC-0001`, etc.), linked evidence, and lifecycle history. Click **Investigate** on any incident.
5. **Investigation (Layer 2):** Review the 10-node LangGraph investigation output:
   - Competing **Hypotheses Tournament** (clearly marked as NOT verified facts)
   - **Supporting vs Contradicting Evidence**
   - **Observed Facts vs Assumptions**
   - **Timeline**, **Missing Information**, and **Blast Radius**
   - Click **Send to Layer 3 Remediation**.
6. **Evidence Graph:** Open `/evidence-graph` to explore the dynamic graph connecting Services → Evidence → Incidents → Hypotheses → Remediation, and click any node to inspect metadata.
7. **Remediation (Layer 3):** Compare generated strategies, inherent/residual risk, feasibility, reversibility, what-if outlook, validation plan, and manual rollback plan (`execution_allowed = false`). Click **Submit for Human Approval**.
8. **Approval Center:** Record **Approve**, **Reject**, or **Request Further Investigation** with mandatory reasoning.
9. **Agent Runs:** Inspect every real LangGraph agent execution with input/output JSON and duration.
10. **Audit & Reports:** Verify the SHA-256 hash chain and download JSON, CSV, or Markdown reports.

## ML Training Center Settings (using `06_ml_training_dataset.csv`)

| Model | Target Column | Text Column | Feature Columns |
|---|---|---|---|
| **Isolation Forest** | *(none)* | *(none)* | `latency_ms`, `cpu_pct`, `memory_pct`, `error_rate_pct`, `db_connections`, `queue_depth` |
| **Random Forest Classifier** | `incident_category` | *(none)* | `latency_ms`, `cpu_pct`, `memory_pct`, `error_rate_pct`, `db_connections`, `queue_depth` |
| **TF-IDF + Logistic Regression** | `incident_category` | `log_message` | *(auto)* |
| **Random Forest Regressor** | `risk_score` | *(none)* | `latency_ms`, `cpu_pct`, `memory_pct`, `error_rate_pct`, `db_connections`, `queue_depth` |
