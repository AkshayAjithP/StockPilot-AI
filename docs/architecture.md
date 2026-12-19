# StockPilot AI — Milestone 1 Architecture

## Overview

Milestone 1 establishes the application foundation, real backend authentication, PostgreSQL/Neon database wiring, and the responsive Login and Dashboard shell.

## Component Boundaries

- **Frontend (`frontend/`)**: React + TypeScript + Vite. Communicates with the FastAPI backend exclusively over HTTP JSON APIs using `credentials: "include"` so HttpOnly session cookies are sent automatically. No database credentials or secrets exist in frontend code.
- **Backend (`backend/`)**: Python + FastAPI + SQLAlchemy 2.0 + Alembic. Handles authentication, password hashing (Argon2id), server-side sessions, CSRF validation, and health checks.
- **Database (PostgreSQL / Neon)**: Managed PostgreSQL accessed via `DATABASE_URL`. Only the minimum identity schema is created in Milestone 1: `companies`, `users`, and `sessions`.
- **Future MCP Boundary**: Rust and RMCP will be introduced in a later milestone strictly for MCP server development—never for authentication, REST APIs, or core business/database logic.

## Authentication Flow

1. User submits email, password, and optional `remember_me` flag to `POST /api/v1/auth/login`.
2. Backend normalizes email, looks up the user, and verifies the password against the Argon2id hash.
3. On success, backend creates a row in `sessions` storing only the SHA-256 hash of an opaque random session token plus a CSRF token.
4. Backend sets:
   - `stockpilot_session`: `HttpOnly`, `SameSite=lax`, `Secure` (configured via `COOKIE_SECURE`).
   - `stockpilot_csrf`: readable cookie matching the session CSRF token (also returned in JSON).
5. Protected routes (such as `GET /api/v1/auth/me`) validate the session token hash, expiry, revocation status, and active user/company state.
6. State-changing authenticated endpoints (such as `POST /api/v1/auth/logout`) require the `X-CSRF-Token` header to match the session CSRF token using constant-time comparison.
7. Logout revokes the session row in PostgreSQL and clears both cookies.
