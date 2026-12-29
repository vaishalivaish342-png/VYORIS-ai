# EvidenceGraph AI — System Architecture

## 1. End-to-End Three-Layer Architecture

```mermaid
flowchart LR
  U["User / Authorized Source"] --> I["Data Sources API\n(CSV/XLSX/JSON/LOG + PII Masking)"]
  I --> DB[("PostgreSQL / SQLite\nTenant-Isolated ORM")]
  DB --> L1["Layer 1: Detection Engine\n(Threshold + Z-Score + Optional IForest + Log Bursts)"]
  L1 --> INC["Persisted Incidents & Alerts"]
  INC --> L2["Layer 2: LangGraph Multi-Agent Engine\n(10 Specialized Agents + TF-IDF RAG)"]
  L2 --> EG["Dynamic Evidence Graph\n& BFS Blast Radius"]
  L2 --> L3["Layer 3: Remediation Support\n(Risk, What-If, Validation, Rollback)"]
  L3 --> APP["Human Approval Center\n(execution_allowed = false)"]
  APP --> AUD["Hash-Chained Audit Log\n& JSON/CSV/MD Reports"]
  DB --> ML["ML Training Center\n(IForest, RF Clf, TF-IDF+LR, RF Reg)"]
  ML -. "Supporting Signal Only" .-> L1
```

## 2. Database Entities
All operational records carry `tenant_id` for strict workspace isolation:
- **Auth & RBAC:** `tenants`, `users`, `password_reset_tokens`, `revoked_tokens`, `login_attempts`
- **Ingestion & Topology:** `data_sources`, `uploaded_files`, `services`, `service_dependencies`, `log_entries`, `telemetry_points`
- **Layer 1 Detection:** `alerts`, `incidents`, `evidence`, `incident_events`
- **Layer 2 Investigation:** `investigations`, `hypotheses`, `agent_executions`
- **Layer 3 Remediation & Oversight:** `remediation_strategies`, `risk_assessments`, `validation_plans`, `rollback_plans`, `approval_packages`, `approval_decisions`
- **ML Training Center:** `ml_datasets`, `ml_models`, `ml_evaluations`
- **Governance & Config:** `audit_events`, `notifications`, `tenant_configs`

## 3. Layer 2 LangGraph Agent Roster
1. **Incident Understanding Agent** — Extracts metadata, keywords, signal availability, and runs prompt-injection guard checks.
2. **Evidence Retrieval Agent** — TF-IDF cosine-similarity RAG retrieval over persisted logs, telemetry, alerts, and user inputs.
3. **Log Analysis Agent** — Scans persisted log entries (skipped honestly when no logs exist).
4. **Metric Analysis Agent** — Scans persisted telemetry anomalies (skipped honestly when no telemetry exists).
5. **Service Dependency Agent** — Reads uploaded dependency topology edges.
6. **Root Cause Hypothesis Agent** — Generates competing hypotheses strictly referencing retrieved `evidence_id` values.
7. **Hypothesis Evaluation Agent** — Transparent tournament scoring coverage, source diversity, and contradictions.
8. **Counterfactual Verification Agent** — Evaluates whether hypotheses could be downstream symptoms and lists missing evidence.
9. **Blast Radius Agent** — Computes multi-hop downstream impact via BFS over persisted dependency edges.
10. **Investigation Summary Agent** — Separates facts from assumptions, abstains on insufficient evidence, and calls an optional configured OpenAI-compatible LLM (Qwen/vLLM/Ollama/OpenAI).

## 4. Security Architecture
- **Password Storage:** `bcrypt` (cost factor 12).
- **Sessions:** Short-lived JWT access tokens + refresh tokens (returned in Bearer JSON and `HttpOnly; SameSite=Lax` cookies), server-side `jti` revocation on logout.
- **MFA:** Optional TOTP MFA (`pyotp`), secrets encrypted at rest with Fernet.
- **Brute-Force Protection:** Automatic lockout after configurable failed login attempts (default 5 attempts, 15 min lockout).
- **RBAC:** `viewer`, `analyst`, `engineer`, `approver`, `admin` enforced server-side on every endpoint.
- **Data Protection:** Automatic regex PII/secret masking on ingestion and prompt-injection flagging before LLM prompts.
- **Read-Only Safety Invariant:** `execution_allowed` is forced to `false` in Pydantic config validation, DB models, API responses, and service logic.
- **Audit Integrity:** Sequential SHA-256 hash chain across tenant `audit_events` with live verification endpoint.
