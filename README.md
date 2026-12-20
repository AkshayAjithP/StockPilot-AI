# StockPilot AI

Enterprise multi-warehouse inventory management platform.

> **Milestone 1 — Application Foundation, Login Page & Dashboard Shell**
>
> This milestone delivers the clean frontend/backend foundation, real server-verified authentication backed by PostgreSQL/Neon, the login experience, and the responsive dashboard shell. Domain inventory modules (products, warehouses, orders, transfers, reports, MCP) will be introduced in subsequent milestones.

## Architecture & Repository Layout

```text
stockpilot-ai/
├── frontend/          # React 18 + TypeScript + Vite
├── backend/           # Python 3.13 + FastAPI + SQLAlchemy 2 + Alembic
├── docs/              # Architecture documentation
├── .env.example       # Root environment template
├── .gitignore
└── README.md
```

- **Frontend**: React, TypeScript, Vite, React Router, Lucide icons, modular CSS design tokens.
- **Backend**: FastAPI, SQLAlchemy 2.0, Alembic, `psycopg` v3, Argon2id password hashing, HttpOnly cookie sessions with CSRF protection.
- **Database**: PostgreSQL (configured for **Neon** via `DATABASE_URL`).
- **Architecture boundary**: Rust and RMCP are reserved strictly for future MCP server development. No Rust services or LLM/OpenRouter integrations exist in Milestone 1.

## Environment Variables

### Backend (`backend/.env`)

Copy the template:

```bash
cp backend/.env.example backend/.env
```

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string (for Neon: `postgresql+psycopg://USER:PASSWORD@HOST.neon.tech/DB?sslmode=require`) |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins (e.g. `http://localhost:5173`) |
| `COOKIE_SECURE` | Set `true` in HTTPS production environments, `false` for local HTTP development |
| `COOKIE_SAMESITE` | Cookie SameSite policy (`lax`, `strict`, or `none`) |
| `SESSION_TTL_HOURS` | Standard session lifetime (default: `12`) |
| `REMEMBER_ME_TTL_DAYS` | Extended session lifetime when "Remember me" is selected (default: `30`) |
| `SEED_COMPANY_NAME` | Initial company name for controlled seeding |
| `SEED_COMPANY_SLUG` | Unique company slug |
| `SEED_ADMIN_EMAIL` | Initial administrator email address |
| `SEED_ADMIN_FULL_NAME` | Initial administrator display name |
| `SEED_ADMIN_PASSWORD` | Initial administrator password (minimum 8 chars; never commit real passwords) |

### Frontend (`frontend/.env`)

Copy the template:

```bash
cp frontend/.env.example frontend/.env
```

| Variable | Description |
| --- | --- |
| `VITE_API_BASE_URL` | Base URL of the FastAPI backend (default: `http://localhost:8000`) |

## Local Development Setup

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# Configure backend/.env with your Neon PostgreSQL DATABASE_URL and seed credentials
alembic upgrade head
python -m app.scripts.seed

# Start FastAPI server
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser.

## Running Tests

### Backend Tests

```bash
cd backend
.venv/bin/pytest -v
```

### Frontend Tests & Build

```bash
cd frontend
npm test
npm run build
```

## Authentication Endpoints

| Method | Path | Protection | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health` | Public | Service & database connectivity check |
| `POST` | `/api/v1/auth/login` | Public | Validates credentials, issues HttpOnly session cookie + CSRF token |
| `GET` | `/api/v1/auth/me` | Session cookie | Returns authenticated user and company profile |
| `POST` | `/api/v1/auth/logout` | Session cookie + `X-CSRF-Token` | Revokes session in PostgreSQL and clears cookies |

Public registration is intentionally disabled. Initial company and administrator accounts are created exclusively through `python -m app.scripts.seed`.

## UI Design System

All frontend pages and components follow the permanent StockPilot AI design system documented in [docs/UI_DESIGN_GUIDELINES.md](docs/UI_DESIGN_GUIDELINES.md) and enforced via `.agent/rules/ui-design-system.md`.
