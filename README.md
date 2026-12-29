# EvidenceGraph AI

**AI-Powered Incident Detection, Investigation, Root Cause Analysis, and Safe Remediation Decision Support Platform**

Built from scratch for the **IIT Madras / FedEx SMART Center Hackathon**.

## Core Principle

```
REAL USER INPUT → REAL PROCESSING → EVIDENCE-BASED AI ANALYSIS → SAFE HUMAN DECISION → AUDITABLE RESULT
```

- **Zero Mock Data:** No fake incidents, fake telemetry, fake logs, fake root causes, fake charts, or pre-populated demonstration data. Empty workspaces show honest empty states.
- **Strict Read-Only Safety:** `execution_allowed = false` is enforced as a backend invariant across config, incidents, remediation strategies, approval packages, and approval decisions. Human approval NEVER triggers automatic infrastructure execution.
- **Real Multi-Agent Orchestration:** Layer 2 runs a genuine **LangGraph `StateGraph`** coordinating 10 specialized agents with real execution traces persisted in the database.
- **Real ML Training Center:** Genuine **scikit-learn** pipelines for Isolation Forest, Random Forest Classifier, TF-IDF + Logistic Regression, and Random Forest Regressor with leakage-safe train/test splits and joblib artifact persistence.
- **Separate Authentication Screens + 12 Main Dashboard Pages:** Complete bcrypt + JWT + optional TOTP MFA + brute-force lockout + RBAC + tenant isolation.

## Architecture Overview

- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, LangGraph, scikit-learn, pandas, openpyxl, httpx, bcrypt, pyotp, python-jose, cryptography.
- **Database:** PostgreSQL 16 (production / Docker Compose) with full SQLite support for standalone local execution and isolated pytest runs.
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons — lazy-loaded routes with lavender/violet/white enterprise SaaS styling.

### 12 Main Dashboard Pages
1. Overview (`/`)
2. Data Sources (`/data-sources`)
3. Monitoring (`/monitoring`)
4. Incidents (`/incidents`)
5. Investigation (`/investigation`)
6. Evidence Graph (`/evidence-graph`)
7. Remediation (`/remediation`)
8. Approval Center (`/approvals`)
9. ML Training Center (`/ml-training`)
10. Agent Runs (`/agent-runs`)
11. Audit & Reports (`/audit-reports`)
12. Settings (`/settings`)

### 5 Separate Authentication Screens
1. Login (`/login`)
2. Registration / Workspace Creation (`/register`)
3. Forgot Password (`/forgot-password`)
4. Reset Password (`/reset-password`)
5. Unauthorized / Access Denied (`/unauthorized`)

## Quick Start (Local Standalone)

### 1. Environment Configuration
```bash
cp .env.example .env
# Edit .env to set JWT_SECRET_KEY, ENCRYPTION_KEY, DATABASE_URL, and optional LLM_* settings.
```

### 2. Backend Setup
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt

# Option A: Use PostgreSQL from .env
# Option B: Use standalone SQLite (no Postgres required):
#   set DATABASE_URL=sqlite:///./data/evidencegraph.db

alembic upgrade head

# Controlled initial administrator bootstrap (NO hardcoded default accounts):
python -m app.services.cli_setup --email admin@yourorg.com --password "YourStrongPassword!1" --name "Platform Admin" --tenant "Your Workspace"

uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API documentation is served at `http://127.0.0.1:8000/api/docs`.

### 3. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Unauthenticated users are automatically redirected to `/login`.

## Quick Start (Docker Compose with PostgreSQL)
```bash
cp .env.example .env
# Set strong JWT_SECRET_KEY, ENCRYPTION_KEY, and POSTGRES_PASSWORD in .env
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000/api/docs`

## Running Automated Tests
All tests run against an isolated temporary SQLite database and never touch production data:
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
