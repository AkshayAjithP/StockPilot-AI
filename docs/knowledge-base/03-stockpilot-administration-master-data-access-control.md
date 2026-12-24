# 03 — StockPilot Administration, Master Data & Access Control

## Document information

| Field | Value |
| --- | --- |
| Document ID | SP-KB-03 |
| Title | StockPilot Administration, Master Data & Access Control |
| Version | 1.0 |
| Scope | GLOBAL |
| Date | 24 December 2026 |
| Status | Published |
| Format | PDF and Markdown |
| Audience | Super Admins, Company Admins, Warehouse Managers, security reviewers, developers and StockPilot AI Assistant |
| Companion documents | SP-KB-01 (System Overview, v1.0), SP-KB-02 (Inventory Operations & Business Rules, v1.0) |
| Source of truth | StockPilot backend models, services, API dependencies, config, frontend navigation and Alembic migrations `0001`–`0030` |

This document complements **SP-KB-01** and **SP-KB-02** by detailing how StockPilot governs companies, warehouses, users, roles, authentication, security controls, master data, settings, audit logs and notifications.

Status labels:

- **Implemented**: enforced by backend code and/or database constraints.
- **Limitation**: current confirmed boundary in the implementation.
- **Deferred / Planned**: not present in the current release.

---

## Chapter 1 — Company administration

### 1.1 Company lifecycle and ownership

In StockPilot, a **company** is the tenant boundary. Almost every business record (warehouses, categories, products, suppliers, customers, orders, balances, ledger entries, valuation movements, notifications and settings) belongs to exactly one `company_id`.

- Only **`superadmin`** can access Company Management APIs (`/api/v1/companies`) and the `/dashboard/companies` page.
- Required fields on create/edit: `code` (unique across the platform), `name` and active status (`is_active`).
- Optional fields: `email`, `phone`, `website`, `tax_id`, `address`, `city`, `state`, `postal_code`, `country` and `description`.

### 1.2 Company status and cascading deletion

- **Deactivation:** When a company is marked inactive (`is_active = false`), its users can no longer sign in and existing sessions are rejected. Operational records remain preserved.
- **Permanent cascading deletion (`delete_company_with_cascade`):**
  - Available exclusively to `superadmin`.
  - Requires typing the **exact company name** in the confirmation dialog and an explicit final confirmation click.
  - Deletes all company-scoped dependent records inside a single transaction without affecting any other company.
  - Writes a platform-level record to `company_deletion_audits` storing `deleted_company_id`, `deleted_company_code`, `deleted_company_name`, `initiated_by_user_id`, `initiated_by_email`, `result`, `deleted_counts` (per-table counts), `error_summary` and `created_at`.

### 1.3 Super Admin responsibilities and company isolation

- `superadmin` accounts are platform-level and **must** have `company_id = NULL`. Operational roles (`company_admin`, `warehouse_manager`, `warehouse_staff`) **must** have a non-null `company_id`.
- Backend query helpers (`resolve_list_company_id`, `resolve_target_company_id`, `resolve_create_company_id` in `app/api/deps.py`) derive the effective company scope from the authenticated session for all operational roles and ignore frontend-supplied `company_id` values.

---

## Chapter 2 — Warehouse administration

### 2.1 Creation and configuration

Warehouses represent physical stock sites belonging to a single company (`warehouses.company_id`).

- Created, edited, activated and deactivated by `superadmin` (any company) or `company_admin` (own company only).
- Each warehouse has a company-unique `code`, `name`, optional address/description and `is_active`.
- Physical sub-locations (**Zones & Bins**, migration `0027`) belong to one `(company_id, warehouse_id)` via `warehouse_zones` and `warehouse_bins`.

### 2.2 Company-to-warehouse relationships and assignments

- `user_warehouse_assignments` maps users to permitted warehouses.
- `company_admin` automatically accesses **all** warehouses in their company and does not require explicit warehouse assignments.
- `warehouse_manager` belongs to one company and must be assigned **one or more** active warehouses within that company.
- `warehouse_staff` belongs to one company and must be assigned **exactly one** active warehouse within that company.
- Cross-company warehouse assignment is rejected by backend validation.

### 2.3 Warehouse status and access restrictions

- Inactive warehouses cannot receive new stock movements or new user assignments.
- The frontend top bar includes a **Global Warehouse Switcher** (`WarehouseContext`) persisted in `localStorage`. Selections are validated against backend-authorized warehouses; `warehouse_staff` remains locked to their assigned warehouse.
- UI hiding is never the sole security boundary: backend dependencies enforce warehouse scoping on every query and mutation.

---

## Chapter 3 — User management

### 3.1 User creation and role hierarchy

User Management (`/api/v1/users`, `/dashboard/user-management`) follows a strict hierarchy:

- **`superadmin`**: can create and manage all four roles across all companies (only role allowed to create `company_admin` accounts).
- **`company_admin`**: can create and manage `warehouse_manager` and `warehouse_staff` within their own company only. Cannot create or modify `superadmin` or other `company_admin` accounts.
- **`warehouse_manager`**: can manage `warehouse_staff` assigned to their own assigned warehouses only.
- **`warehouse_staff`**: has no access to User Management.

### 3.2 User invitations and activation (G-04)

- Administrators can invite users via `user_invitations`.
- Invitation statuses (`INVITATION_STATUSES`): `PENDING`, `ACCEPTED`, `REVOKED`, `EXPIRED`.
- Email delivery statuses (`DELIVERY_STATUSES`): `PENDING`, `SENT`, `FAILED`.
- Default invitation TTL: **`72` hours** (`invitation_ttl_hours`).
- Partial unique index `uq_user_invitations_pending_email_company` prevents duplicate pending invitations for the same email in the same company.
- Tokens are stored hashed (`token_hash`). Accepting an invitation at `/accept-invitation` creates/activates the user account.
- **Limitation:** Production SMTP delivery is currently disabled (`SMTP_ENABLED=false`) until production SMTP credentials are configured in Secret Manager and `deploy-backend.yml`. Local development captures emails in Mailpit (`127.0.0.1:8025`).

### 3.3 Password management, reset and deactivation

- **Self-service Change Password:** Available to all four roles under **Account Settings** (`/dashboard/account-settings`). Requires the current password and revokes active sessions on password change.
- **Forgot / Reset Password (`/forgot-password`, `/reset-password`):**
  - Default reset token TTL: **`30` minutes** (`password_reset_ttl_minutes`).
  - Rate limit: max **`5` requests per `15` minutes** (`password_reset_max_requests`, `password_reset_window_minutes`).
  - Tokens stored hashed in `password_reset_tokens`.
- **User Deactivation:** Setting `is_active = false` revokes active sessions immediately and prevents future sign-ins while preserving historical audit trails and document references.

---

## Chapter 4 — Roles and permissions

### 4.1 Official roles

| Role Code | Display Name | Company Ownership | Warehouse Scope |
| --- | --- | --- | --- |
| `superadmin` | Super Admin | `company_id = NULL` (platform-wide) | All warehouses across all companies |
| `company_admin` | Company Admin | Exactly one `company_id` | All warehouses in own company |
| `warehouse_manager` | Warehouse Manager | Exactly one `company_id` | One or more assigned warehouses |
| `warehouse_staff` | Warehouse Staff | Exactly one `company_id` | Exactly one assigned warehouse |

### 4.2 Role-permission matrix (from `app/models/roles.py`)

| Module / Capability | `superadmin` | `company_admin` | `warehouse_manager` | `warehouse_staff` |
| --- | :---: | :---: | :---: | :---: |
| **Companies** (`SUPERADMIN_ROLES`) | Full | No | No | No |
| **Warehouses** | Full (all) | Full (own co.) | Read (assigned) | Read (assigned) |
| **Categories & Products** (`MASTER_DATA_*`) | Full (all) | Full (own co.) | Read (own co.) | Read (own co.) |
| **Suppliers & Catalogue** (`SUPPLIER_READ_ROLES`) | Full (all) | Full (own co.) | Read (own co.) | No |
| **Customers** (`CUSTOMER_*`) | Full (all) | Full (own co.) | Read (own co.) | Read (own co.) |
| **CSV Bulk Import** | Full | Own co. | No | No |
| **Inventory Read** (`INVENTORY_READ_ROLES`) | All | Own co. | Assigned | Assigned |
| **Inventory Adjust / Request** (`INVENTORY_ADJUST_ROLES`) | Yes | Yes | Yes (assigned) | No |
| **Inventory Admin / Valuation Cost** (`INVENTORY_ADMIN_ROLES`) | Yes | Yes | No | No |
| **PO Create & Submit** (`PO_CREATE_SUBMIT_ROLES`) | Yes | Yes | Yes | No |
| **PO Approve / Admin** (`PO_ADMIN_ROLES`) | Yes | Yes | No | No |
| **PO Receive / GRN** (`PO_RECEIVE_ROLES`) | Yes | Yes | Yes | Yes |
| **SO Create & Submit** (`SO_CREATE_SUBMIT_ROLES`) | Yes | Yes | Yes | No |
| **SO Approve / Admin** (`SO_ADMIN_ROLES`) | Yes | Yes | No | No |
| **SO Fulfil / GI** (`SO_FULFIL_ROLES`) | Yes | Yes | Yes | Yes |
| **Transfers Create / Submit** (`TRANSFER_CREATE_SUBMIT_ROLES`) | Yes | Yes | Yes | No |
| **Transfers Approve / Admin** (`TRANSFER_ADMIN_ROLES`) | Yes | Yes | No | No |
| **Transfers Dispatch / Receive** (`TRANSFER_EXECUTE_ROLES`) | Yes | Yes | Yes | Yes |
| **Reports Read** (`REPORT_READ_ROLES`) | All | Own co. | Assigned | Assigned |
| **User Management** (`USER_MANAGER_ROLES`) | All roles | Mgr & Staff (own co.) | Staff (assigned) | No |
| **Company Settings** | Yes | Own co. | No | No |
| **Audit Logs** | Platform-wide | Own co. | Assigned / limited | No |
| **AI Assistant (`GLOBAL` KB)** | Yes | Yes | Yes | Yes |
| **Active Sessions / Change Password** | Own account | Own account | Own account | Own account |

---

## Chapter 5 — Authentication and security

### 5.1 Session management and cookies

- Passwords are hashed with **Argon2id** (`argon2-cffi`).
- Cookie-based server-side sessions stored in PostgreSQL (`sessions`), with `last_activity_at` tracking (migration `0019`, G-17).
- Production session cookie name is literally **`__session`** (required by Firebase Hosting Cloud Run rewrites). Development uses `stockpilot_session`.
- Flags in production: `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, `HttpOnly`.
- Default TTLs: **`12` hours** standard (`session_ttl_hours`), **`30` days** with Remember Me (`remember_me_ttl_days`).
- Users can inspect their own active sessions, identify the current session, revoke individual sessions, or revoke all other sessions under **Account Settings**.

### 5.2 CSRF protection

- Double-submit cookie/header verification (`stockpilot_csrf` cookie + `X-CSRF-Token` header) enforced via `verify_csrf_for_session` on state-changing routes including `/api/v1/ai/ask`, master data mutations, user management and order workflows.
- Missing or mismatched CSRF tokens return HTTP **`403`**.

### 5.3 Login rate limiting and account lockout (G-01)

Implemented via PostgreSQL `login_throttle_buckets` (works consistently across multiple Cloud Run instances):

| Setting | Default | Purpose |
| --- | --- | --- |
| `login_max_failed_attempts` | `5` | Per-account failures before lockout |
| `login_account_window_minutes` | `15` | Rolling window for account failures |
| `login_account_lockout_minutes` | `15` | Temporary lockout duration |
| `login_ip_max_failed_attempts` | `20` | Per-IP failures within window |
| `login_ip_window_minutes` | `15` | Rolling window for IP failures |
| `login_trusted_proxy_hops` | `0` | Ignores spoofed `X-Forwarded-For` unless explicitly configured |

Uvicorn runs without wildcard `--forwarded-allow-ips='*'` to prevent IP spoofing.

### 5.4 Security boundaries

- **Multi-tenancy:** Every query filters by authenticated `company_id` (and assigned `warehouse_id` where applicable).
- **AI RAG boundary:** Browsers never call the Rust `ai-service` directly. FastAPI validates session + CSRF and calls Rust with constant-time `X-Internal-Service-Token`. Knowledge PDFs are served only from the explicit `KNOWLEDGE_DOCUMENT_REGISTRY` allowlist (`local` in dev, private `gcs` in prod).
- **Deferred security feature:** Multi-factor authentication (MFA) and SSO (G-22) are **deferred**.

---

## Chapter 6 — Product master data

- Company-scoped catalogue (`products.company_id`). `sku` is unique per company (normalized to uppercase).
- Attributes: `name`, `category_id` (active category in same company), `unit_of_measure`, optional `description`, `barcode`, `is_active`.
- Optional traceability flags (`track_batches`, `track_serials`, `track_expiry`, migration `0027`, default `false`).
- Hierarchical categories (`categories.parent_id`) prevent self-parenting, circular ancestry and deleting categories that still hold products or child categories.
- **Units of measurement:** Grouped presets in the UI (`UnitSelector`), supporting keyboard selection (`Arrow` / `Enter` / `Tab`).
- **Product images (G-24):** Validated by magic bytes (PNG, JPEG, WebP; max `5 MB`), stored outside PostgreSQL. `ProductOut` exposes `has_image` boolean and never leaks `image_storage_key`. **Limitation:** Production uploads return HTTP **`503`** until persistent GCS object storage is configured.
- Products are company-wide definitions; stock balances live separately per `(company_id, warehouse_id, product_id)`.

---

## Chapter 7 — Supplier administration

- Company-scoped `suppliers` with unique uppercase `code`, required `name`, optional contact/address/tax/website/notes fields and `is_active`.
- Deactivation preserves purchasing history; suppliers are not hard-deleted.
- **Access:** `superadmin` and `company_admin` have full CRUD; `warehouse_manager` has read-only access; `warehouse_staff` has **no access** (`SUPPLIER_READ_ROLES`).
- **Supplier-Product Catalogue (`supplier_products`, G-16):** Maps supplier SKUs, purchase prices, MOQ, lead times and a single preferred supplier per product (`uq_supplier_products_preferred_per_product`).
- **CSV Bulk Import (G-13):** Supports `categories`, `products`, `suppliers` and `customers` (`superadmin` and `company_admin` only) with template download, validation preview and partial-success commit. Supplier CSV imports set `is_active = True` by default and reject duplicate codes or invalid email formats.

---

## Chapter 8 — Company and warehouse settings

Persisted in `company_settings` (one row per `company_id`, unique constraint `uq_company_settings_company_id`):

| Setting | Default | Validation / Constraint |
| --- | --- | --- |
| `base_currency` | `INR` | 3-character currency code |
| `timezone` | `UTC` | IANA timezone string |
| `fiscal_year_start_month` | `4` | Integer `1`–`12` |
| `default_warehouse_id` | `NULL` | Composite FK enforcing same `company_id` |
| `negative_stock_policy` | `BLOCK` | Check constraint allows `'BLOCK'` only |
| `purchase_order_prefix` | `PO` | Max `10` chars; changing prefix preserves sequence counter |
| `sales_order_prefix` | `SO` | Max `10` chars; changing prefix preserves sequence counter |
| `stock_transfer_prefix` | `TR` | Max `10` chars; changing prefix preserves sequence counter |

**Warehouse-specific configuration:** Each warehouse stores its own active flag, address, description, **zones** (`warehouse_zones`) and **bins** (`warehouse_bins`). Currency, numbering and negative-stock policies are company-level only (not per-warehouse).

---

## Chapter 9 — Audit and accountability

### 9.1 Append-only `audit_events` (G-05)

PostgreSQL trigger **`trg_audit_events_immutable`** (migration `0018`) blocks `UPDATE` and `DELETE` on `audit_events`.

Recorded columns: `id`, `event_id` (unique), `occurred_at`, `actor_user_id`, `actor_email_snapshot`, `actor_role_snapshot`, `company_id`, `company_name_snapshot`, `warehouse_id`, `action`, `entity_type`, `entity_id`, `entity_label`, `outcome` (`SUCCESS` / `FAILURE`), `request_id`, `source` (`API` / `SYSTEM` / `WORKER`), `metadata_json` and `changes_json`.

Secrets and sensitive credentials are sanitized before persisting audit payloads.

### 9.2 Coverage and access

- Audit hooks record auth/security events, invitations, password resets, user management, company/settings changes, master data CRUD, purchasing, sales, goods receipts/issues, transfers, adjustments, cycle counts, returns and reversals.
- Company deletions persist a dedicated platform-level row in `company_deletion_audits` so history survives cascading deletion.
- **Access:** `superadmin` sees platform-wide audit events; `company_admin` sees own company only; `warehouse_manager` sees permitted warehouse-scoped events; `warehouse_staff` has no access to Audit Logs.

---

## Chapter 10 — Notifications and operational administration

### 10.1 Implemented notifications (G-12)

Persisted in `notifications` with columns: `company_id`, `warehouse_id`, `user_id`, `event_type`, `severity`, `title`, `message`, `entity_type`, `entity_id`, `dedupe_key` (unique per company), `is_read`, `read_at` and `created_at`.

Producers emit notifications inside the same transaction as business events:

- Low-stock and out-of-stock alerts.
- Sales order approvals.
- Purchase order approvals.
- Stock adjustment requests requiring approval.
- Cycle counts requiring review.
- Stock transfer events.

Displayed in the TopNav **Notification Bell** (`NotificationBell.tsx`).

### 10.2 Scheduled reports and deferred capabilities

- **Scheduled reports (G-23):** Persist schedules in `report_schedules` (`DAILY`, `WEEKLY`, `MONTHLY`, timezone-aware) and run history in `report_schedule_runs` (unique `(schedule_id, occurrence_key)`). Executed via `POST /api/v1/reports/schedules/dispatch-due` protected by `X-Scheduler-Token`.
- **Deferred / Not yet configured in production:**
  - Cloud Scheduler job & `REPORT_SCHEDULER_TOKEN` secret (endpoint fails closed with HTTP `403`).
  - SMTP email delivery for invitations, password resets and scheduled reports (`SMTP_ENABLED=false`).
  - Per-user granular notification preference toggles (not implemented).

---

## Chapter 11 — Administrative workflows

1. **Create a new company (`superadmin`):** Open **Companies** → Create Company → enter unique `code`, `name`, optional details, `Active` status → Save.
2. **Set up warehouses (`superadmin` or `company_admin`):** Open **Warehouses** → select company (if Super Admin) → enter unique `code`, `name`, address, `Active` → optionally configure Zones & Bins under **Zones & Bins**.
3. **Create a Company Admin (`superadmin` only):** Open **User Management** → Create User (or Invite) → select role `company_admin` and target company (no individual warehouse assignment needed).
4. **Create Warehouse Managers and Staff (`superadmin` or `company_admin`):** Open **User Management** → pick company → pick `warehouse_manager` (1+ active warehouses) or `warehouse_staff` (exactly 1 active warehouse) → Save.
5. **Update warehouse access:** Edit user in **User Management** → add/remove active warehouses from the **same company** → changes apply immediately on next request.
6. **Deactivate a user:** Edit user → set status Inactive → active sessions are revoked immediately; historical audit and ledger entries remain intact.
7. **Update company settings:** Open **Settings** → adjust `base_currency`, `timezone`, `fiscal_year_start_month`, `default_warehouse_id` or document prefixes (`PO`, `SO`, `TR`) → Save. Sequence counters are preserved.
8. **Maintain products and suppliers:** Use **Categories** → **Products** (and **Suppliers** / **Supplier Catalogue**) or **Bulk Import** (`/dashboard/imports`) with template download, preview validation and partial-success commit.

---

## Chapter 12 — Troubleshooting and security scenarios

| Symptom / Scenario | Likely Cause & Resolution |
| --- | --- |
| **User cannot access a warehouse** | Warehouse is inactive, belongs to another company, or is not assigned to the `warehouse_manager`/`warehouse_staff`. Check assignments in **User Management**. |
| **User cannot see a menu item** | Sidebar hides routes outside the role's `allowedRoles` (for example, `warehouse_staff` cannot see **Suppliers**, **User Management**, or **Audit Logs**). |
| **403 on `POST` / `PATCH` / `DELETE` or `/api/v1/ai/ask`** | Missing or expired `X-CSRF-Token` header, or insufficient role permissions. Refresh session or sign in again. |
| **Login temporarily locked (HTTP 429)** | Exceeded `5` failed attempts in `15` min (account bucket) or `20` per IP. Wait `15` min for lockout window to expire. |
| **401 on authenticated pages** | User or company was deactivated, password was changed (revoking sessions), or session expired. |
| **Cross-company access attempt** | Returns `403` or `404` (anti-enumeration). Backend ignores client-supplied `company_id` for operational roles. |
| **Invalid role / warehouse assignment** | `superadmin` must have `company_id = NULL`; `warehouse_staff` requires exactly 1 active warehouse; `warehouse_manager` requires ≥ 1 active warehouse in the same company. |
| **Invitation email not received in production** | `SMTP_ENABLED=false` in production until SMTP secrets are configured. In local dev, check Mailpit at `http://127.0.0.1:8025`. |
| **Product image upload returns HTTP 503** | Expected in production until persistent GCS object storage is configured. Works locally in development. |
| **CSV supplier import rejects rows** | Check required `code` and `name`, valid email format, no duplicate codes in file or already present in the company. |

---

## Version history

| Version | Date | Author | Notes |
| --- | --- | --- | --- |
| 1.0 | 24 December 2026 | StockPilot AI | Initial publication verified against StockPilot codebase (`0001`–`0030`). |
