# Rust and Python RAG: real answers

Step B, 2026-12-26 23:31 IST. Written by `backend/scripts/compare_rag.py --paid`.

Models: `openai/text-embedding-3-small` and `openai/gpt-4o-mini`. Knowledge data: a disposable copy of the local tables. Response times include sign-in and a local gateway, and the engines took turns going first.

## Summary

| Measure | Result | Target |
|---|---|---|
| Questions answered by both engines | 1 of 1 | 1 |
| Same sources and pages, in the same order | 1 of 1 | 1 |
| Same grounded or insufficient-evidence result | 1 of 1 | 1 |
| Answered within 30 seconds | 2 of 2 | 2 |
| Facts supported by the sources, Python no worse than Rust | Your review | – |

| Engine | Middle response time | Slowest |
|---|---|---|
| Rust | 5.5 s | 5.5 s |
| Python | 5.2 s | 5.2 s |

Calls to OpenRouter: 4 of at most 20 (0 failed). Tokens: 3,008 in, 352 out. Cost reported by OpenRouter: $0.0006.

## Questions

### E01: What roles exist in StockPilot and what is each role's scope?

Expected: an answer from SP-KB-01, SP-KB-03.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | In StockPilot, the following roles exist along with their respective scopes:<br><br>1. **Super Admin**<br>- **Role Code**: superadmin<br>- **Scope**: The whole platform, not tied to a specific company. This role has access to all warehouses across all companies.<br><br>2. **Company Admin**<br>- **Role Code**: company_admin<br>- **Scope**: One company, with access to all warehouses within that company.<br><br>3. **Warehouse Manager**<br>- **Role Code**: warehouse_manager<br>- **Scope**: One company, with access to one or more assigned warehouses.<br><br>4. **Warehouse Staff**<br>- **Role Code**: warehouse_staff<br>- **Scope**: One company, with access to exactly one assigned warehouse [SP-KB-02, v1.0, pp. 5–6]. | In StockPilot, the following roles exist along with their respective scopes:<br><br>1. **Super Admin**<br>- **Role Code**: superadmin<br>- **Scope**: The whole platform; not tied to a specific company. This role has access to all warehouses across all companies.<br><br>2. **Company Admin**<br>- **Role Code**: company_admin<br>- **Scope**: One company; has access to all warehouses within their own company.<br><br>3. **Warehouse Manager**<br>- **Role Code**: warehouse_manager<br>- **Scope**: One company; can manage one or more assigned warehouses.<br><br>4. **Warehouse Staff**<br>- **Role Code**: warehouse_staff<br>- **Scope**: One company; assigned to exactly one warehouse [SP-KB-02, v1.0, pp. 5–6]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 25, 11.3 Role-based access control<br>SP-KB-01, p. 5, 3.3 How users work in StockPilot<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-03, p. 6–7, 4.2 Role-permission matrix (from app/models/roles.py ) | SP-KB-01, p. 25, 11.3 Role-based access control<br>SP-KB-01, p. 5, 3.3 How users work in StockPilot<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-03, p. 6–7, 4.2 Role-permission matrix (from app/models/roles.py ) | |
| **Result** | Grounded | Grounded | |
| **Time** | 5.5 s | 5.2 s | |
