# Rust and Python RAG: real answers

Step B, 2026-12-26 23:36 IST. Written by `backend/scripts/compare_rag.py --paid`.

Models: `openai/text-embedding-3-small` and `openai/gpt-4o-mini`. Knowledge data: a disposable copy of the local tables. Response times include sign-in and a local gateway, and the engines took turns going first.

## Summary

| Measure | Result | Target |
|---|---|---|
| Questions answered by both engines | 26 of 26 | 26 |
| Same sources and pages, in the same order | 26 of 26 | 24 |
| Same grounded or insufficient-evidence result | 25 of 26 | 24 |
| Answered within 30 seconds | 52 of 52 | 52 |
| Facts supported by the sources, Python no worse than Rust | Your review | – |

| Engine | Middle response time | Slowest |
|---|---|---|
| Rust | 4.0 s | 6.6 s |
| Python | 4.0 s | 7.7 s |

Calls to OpenRouter: 102 of at most 120 (0 failed). Tokens: 90,394 in, 6,409 out. Cost reported by OpenRouter: $0.0140.

## Questions

### E01: What roles exist in StockPilot and what is each role's scope?

Expected: an answer from SP-KB-01, SP-KB-03.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | In StockPilot, the following roles exist along with their respective scopes:<br><br>1. **Super Admin**<br>- **Role Code**: superadmin<br>- **Scope**: The whole platform, not tied to a specific company. This role has access to all warehouses across all companies.<br><br>2. **Company Admin**<br>- **Role Code**: company_admin<br>- **Scope**: One company, with access to all warehouses within that company.<br><br>3. **Warehouse Manager**<br>- **Role Code**: warehouse_manager<br>- **Scope**: One company, with access to one or more assigned warehouses.<br><br>4. **Warehouse Staff**<br>- **Role Code**: warehouse_staff<br>- **Scope**: One company, with access to exactly one assigned warehouse [SP-KB-03, v1.0, pp. 4–5]. | In StockPilot, the following roles exist along with their respective scopes:<br><br>1. **Super Admin**<br>- **Role Code**: superadmin<br>- **Scope**: The whole platform; not tied to a specific company. This role has access to all warehouses across all companies.<br><br>2. **Company Admin**<br>- **Role Code**: company_admin<br>- **Scope**: One company; has access to all warehouses within their own company.<br><br>3. **Warehouse Manager**<br>- **Role Code**: warehouse_manager<br>- **Scope**: One company; can manage one or more assigned warehouses.<br><br>4. **Warehouse Staff**<br>- **Role Code**: warehouse_staff<br>- **Scope**: One company; assigned to exactly one warehouse [SP-KB-03, v1.0, pp. 4–5]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 25, 11.3 Role-based access control<br>SP-KB-01, p. 5, 3.3 How users work in StockPilot<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-03, p. 6–7, 4.2 Role-permission matrix (from app/models/roles.py ) | SP-KB-01, p. 25, 11.3 Role-based access control<br>SP-KB-01, p. 5, 3.3 How users work in StockPilot<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-03, p. 6–7, 4.2 Role-permission matrix (from app/models/roles.py ) | |
| **Result** | Grounded | Grounded | |
| **Time** | 5.3 s | 4.9 s | |

### E02: What technology stack does StockPilot use for backend, frontend, and database?

Expected: an answer from SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | StockPilot utilizes the following technology stack:<br><br>**Frontend:**<br>- **React 18**: Builds the single-page web interface, including pages, dialogs, tables, and forms.<br>- **TypeScript 5**: Types the frontend code, including the request and response shapes of the API.<br>- **Vite 6**: Runs the local development server and builds the production bundle.<br>- **Firebase Hosting**: Serves the built frontend and adds security headers.<br><br>**Backend:**<br>- **Python 3.13**: The programming language used for the backend service.<br>- **FastAPI**: Provides the REST API, validates requests, and enforces security measures such as sign-in and role checks.<br>- **Google Cloud Run**: Runs the backend as a container.<br>- **SQLAlchemy**: Maps database tables to Python models and runs queries.<br><br>**Database:**<br>- **PostgreSQL on Neon**: The production database that holds all company data, sessions, stock ledger, and audit log. It enforces various constraints to maintain data integrity [SP-KB-01, v1.0, pp. 6–7]. | StockPilot uses the following technology stack:<br><br>**Frontend:**<br>- **React 18**: Builds the single-page web interface, including pages, dialogs, tables, and forms.<br>- **TypeScript 5**: Types the frontend code, including the request and response shapes of the API.<br>- **Vite 6**: Runs the local development server and builds the production bundle.<br>- **React Router 6**: Maps browser addresses to pages.<br>- **Firebase Hosting**: Serves the built frontend and adds security headers.<br><br>**Backend:**<br>- **Python 3.13**: The programming language used for the backend service.<br>- **FastAPI**: Provides the REST API, validates requests, and enforces security checks.<br>- **Google Cloud Run**: Runs the backend as a container.<br>- **SQLAlchemy**: Maps database tables to Python models and runs queries.<br>- **Argon2id**: Hashes user passwords.<br><br>**Database:**<br>- **PostgreSQL on Neon**: The production database that holds all company data, sessions, stock ledger, and audit log, enforcing various constraints and row locks.<br><br>This stack supports the overall architecture and functionality of StockPilot, ensuring a robust and secure application environment [SP-KB-01, v1.0, pp. 6–7]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 6, 4. Technology stack<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-01, p. 7, 5.2 Architecture diagram | SP-KB-01, p. 6, 4. Technology stack<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-01, p. 7, 5.2 Architecture diagram | |
| **Result** | Grounded | Grounded | |
| **Time** | 5.8 s | 6.7 s | |

### E03: If a Company Admin uploads a valid 2 MB PNG product image in production, will it be saved to Cloud Run's ephemeral local disk or rejected with HTTP 503?

Expected: an answer from SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | If a Company Admin uploads a valid 2 MB PNG product image in production, it will be rejected with HTTP 503. This is because production image uploads return HTTP 503 until persistent object storage (GCS) is configured, meaning that the images cannot be saved successfully at that time [SP-KB-01, v1.0, p. 28]. | If a Company Admin uploads a valid 2 MB PNG product image in production, it will be rejected with HTTP 503. This is expected behavior until persistent Google Cloud Storage (GCS) object storage is configured, as production image uploads return HTTP 503 under those conditions [SP-KB-02, v1.0, pp. 2–3; SP-KB-03, v1.0, pp. 9–11]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.0 s | 3.3 s | |

### E04: What do the flags track_batches, track_serials, and track_expiry control on a product record?

Expected: an answer from SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The flags `track_batches`, `track_serials`, and `track_expiry` on a product record are optional tracking features that control the traceability of products. Specifically:<br><br>- `track_batches`: This flag indicates whether the product is tracked by batch numbers.<br>- `track_serials`: This flag indicates whether the product is tracked by serial numbers.<br>- `track_expiry`: This flag indicates whether the product is tracked by expiry dates.<br><br>By default, these flags are set to false, meaning that if they are not explicitly enabled, the product will not utilize these tracking methods [SP-KB-01, v1.0, pp. 8–9; SP-KB-03, v1.0, pp. 7–8]. | The flags `track_batches`, `track_serials`, and `track_expiry` on a product record are optional tracking features that control the traceability of products. Specifically:<br><br>- `track_batches`: This flag indicates whether the product is tracked by batch numbers.<br>- `track_serials`: This flag indicates whether the product is tracked by serial numbers.<br>- `track_expiry`: This flag indicates whether the product is tracked by expiry dates.<br><br>By default, these flags are set to false, meaning that if they are not enabled, the product will not be tracked by these specific attributes [SP-KB-01, v1.0, pp. 8–9; SP-KB-03, v1.0, pp. 7–8]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 8–9, 6.2 Products and categories<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-01, p. 29–30, 15. Glossary<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 17, 9.1 Quantities kept for each product in each warehouse | SP-KB-01, p. 8–9, 6.2 Products and categories<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-01, p. 29–30, 15. Glossary<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 17, 9.1 Quantities kept for each product in each warehouse | |
| **Result** | Grounded | Grounded | |
| **Time** | 4.4 s | 4.7 s | |

### E05: How does StockPilot handle over-receiving on a Goods Receipt and what override fields are recorded?

Expected: an answer from SP-KB-04, SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | StockPilot has specific rules for handling over-receiving on a Goods Receipt (GRN). If the received quantity exceeds the remaining open ordered quantity, the system will reject the over-receipt unless an authorized override is provided. This requires the explicit supply of the `over_receive_override` set to true and a written `over_receive_reason`. The override is audited through the fields `override_by_id` and `override_at` [SP-KB-04, v1.0, p. 4].<br><br>The fields recorded for the over-receive override include:<br>- `over_receive_override`: Indicates whether the override is applied.<br>- `over_receive_reason`: The reason for the override.<br>- `override_by_id`: The identifier of the user who authorized the override.<br>- `override_at`: The timestamp of when the override was applied [SP-KB-04, v1.0, p. 4].<br><br>This ensures that any over-receipt is properly documented and authorized within the system. | StockPilot has specific rules for handling over-receiving on a Goods Receipt (GRN). If the quantity received exceeds the remaining open ordered quantity, the system will reject the over-receipt unless an authorized override is provided. This requires the explicit supply of the `over_receive_override` set to true and a written `over_receive_reason`. The override is audited through the fields `override_by_id` and `override_at` [SP-KB-04, v1.0, p. 4].<br><br>The fields recorded for handling over-receiving include:<br>- `over_receive_override`: Indicates whether the over-receive is authorized.<br>- `over_receive_reason`: A written reason for the over-receive.<br>- `override_by_id`: The identifier of the user who authorized the override.<br>- `override_at`: The timestamp of when the override was applied [SP-KB-04, v1.0, p. 4].<br><br>This ensures that all over-receiving actions are documented and can be audited. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-04, p. 4, 4.2 Partial receipts, rejections and over-receive override<br>SP-KB-04, p. 4, 4.1 GRN fields and idempotency<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08) | SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-04, p. 4, 4.2 Partial receipts, rejections and over-receive override<br>SP-KB-04, p. 4, 4.1 GRN fields and idempotency<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08) | |
| **Result** | Grounded | Grounded | |
| **Time** | 5.4 s | 4.9 s | |

### E06: How does Sales Order approval handle insufficient stock and overrides?

Expected: an answer from SP-KB-04.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Sales Order approval in StockPilot handles insufficient stock through a specific process. When a sales order (SO) is approved, it reserves stock based on the ordered quantity. If the available stock is insufficient to cover the ordered quantity, the approval is blocked unless an authorized admin sets the `insufficient_stock_override` to true and provides an `override_reason`. In this case, only the available stock can be reserved, which will not violate the condition that reserved quantity must be less than or equal to on-hand quantity [SP-KB-04, v1.0, pp. 5–6].<br><br>When the override is used, the order is approved with only part of its quantity reserved, and the metadata related to the override (such as who performed it and the reason) is permanently stored on the sales order and recorded in audit events [SP-KB-04, v1.0, p. 5; SP-KB-02, v1.0, p. 6].<br><br>It is important to note that there is no documentation confirming whether the system automatically adds the missing reservation later when stock arrives after an override has been used [SP-KB-02, v1.0, p. 6]. | Sales Order approval in StockPilot handles insufficient stock through a blocking mechanism unless an authorized admin provides an override. When a sales order requests a quantity that exceeds the available stock, the approval is blocked unless the admin sets the `insufficient_stock_override` to true and provides an `override_reason`. In this case, the system reserves only the available stock, ensuring that the reservation does not violate the constraint that reserved quantity must be less than or equal to on-hand quantity [SP-KB-04, v1.0, pp. 5–6].<br><br>When the order is approved with an insufficient stock override, the reserved quantity is adjusted to the available quantity, which may be less than the ordered quantity. This process is recorded in the sales order's metadata, including details about the override [SP-KB-04, v1.0, pp. 5–6; SP-KB-02, v1.0, p. 6].<br><br>Overall, the system ensures that stock reservations are managed carefully to prevent over-reservation and maintain accurate inventory levels. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-04, p. 5, 6.2 Approval, reservation and insufficient-stock handling<br>SP-KB-01, p. 20–21, 10.3 Sales approval<br>SP-KB-02, p. 6, 4.2 Approval and stock reservation<br>SP-KB-01, p. 19, 10.1 Purchase approval<br>SP-KB-04, p. 7, 5 Insufficient Stock<br>SP-KB-04, p. 4, 4.2 Partial receipts, rejections and over-receive override | SP-KB-04, p. 5, 6.2 Approval, reservation and insufficient-stock handling<br>SP-KB-01, p. 20–21, 10.3 Sales approval<br>SP-KB-02, p. 6, 4.2 Approval and stock reservation<br>SP-KB-01, p. 19, 10.1 Purchase approval<br>SP-KB-04, p. 7, 5 Insufficient Stock<br>SP-KB-04, p. 4, 4.2 Partial receipts, rejections and over-receive override | |
| **Result** | Grounded | Grounded | |
| **Time** | 6.6 s | 5.6 s | |

### E07: How many failed login attempts trigger a temporary lockout and what HTTP status code is returned?

Expected: an answer from SP-KB-03, SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | A temporary lockout is triggered after 5 failed login attempts per account within a 15-minute window. The HTTP status code returned during this lockout is 429 (Too Many Requests) [SP-KB-03, v1.0, pp. 7, 11]. | A temporary lockout is triggered after 5 failed login attempts per account within a 15-minute window. The HTTP status code returned during this lockout is 429 (Too Many Requests) [SP-KB-03, v1.0, pp. 7, 11]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-03, p. 7, 5.3 Login rate limiting and account lockout (G-01)<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection | SP-KB-03, p. 7, 5.3 Login rate limiting and account lockout (G-01)<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.0 s | 3.5 s | |

### E08: What image formats and maximum file size are allowed for product image uploads?

Expected: an answer from SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Product image uploads are allowed in the following formats: PNG, JPEG, and WebP. The maximum file size for these images is 5 MB [SP-KB-02, v1.0, pp. 2–3; SP-KB-01, v1.0, p. 28]. | Product images can be in PNG, JPEG, or WebP formats, with a maximum file size of 5 MB [SP-KB-02, v1.0, pp. 2–3]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-01, p. 8–9, 6.2 Products and categories<br>SP-KB-02, p. 4, 2.1 Supplier management<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | SP-KB-02, p. 2–3, 1.1 Product catalogue, categories and units<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-01, p. 8–9, 6.2 Products and categories<br>SP-KB-02, p. 4, 2.1 Supplier management<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.2 s | 2.6 s | |

### E09: Are multi-factor authentication (MFA) and single sign-on (SSO) implemented in StockPilot?

Expected: an answer from SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Multi-factor authentication (MFA) and single sign-on (SSO) are both deferred features in StockPilot, meaning they are not currently implemented in the system. There is no MFA in the backend or frontend, and sign-in is limited to email and password only, with no SSO or external identity provider available [SP-KB-01, v1.0, p. 28]. | Multi-factor authentication (MFA) and single sign-on (SSO) are both deferred features in StockPilot, meaning they are not currently implemented in the system. There is no MFA in the backend or frontend, and sign-in is limited to email and password only, with no SSO or external identity provider available [SP-KB-01, v1.0, p. 28]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection<br>SP-KB-01, p. 6, 4. Technology stack<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-03, p. 9, 10.1 Implemented notifications (G-12) | SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection<br>SP-KB-01, p. 6, 4. Technology stack<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-03, p. 9, 10.1 Implemented notifications (G-12) | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.6 s | 3.3 s | |

### E10: Why are invitation emails not sent in production and where can emails be inspected locally?

Expected: an answer from SP-KB-03.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Invitation emails are not sent in production because the SMTP delivery is currently disabled (SMTP_ENABLED=false) until the production SMTP credentials are configured in Secret Manager and deploy-backend.yml [SP-KB-03, v1.0, p. 4].<br><br>Locally, emails can be inspected using Mailpit, which captures emails during local development. Mailpit can be accessed at http://127.0.0.1:8025 [SP-KB-03, v1.0, p. 4; SP-KB-03, v1.0, p. 11]. | Invitation emails are not sent in production because the SMTP delivery is currently disabled (SMTP_ENABLED=false) until the production SMTP credentials are configured in Secret Manager and deploy-backend.yml [SP-KB-03, v1.0, p. 4].<br><br>Locally, emails can be inspected using Mailpit, which captures emails sent during local development. Mailpit can be accessed at http://127.0.0.1:8025 [SP-KB-03, v1.0, p. 4; SP-KB-03, v1.0, p. 11]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities | SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 28, 14.1 Platform features<br>SP-KB-01, p. 27, 13.2 Production<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Grounded | Grounded | |
| **Time** | 4.0 s | 4.3 s | |

### E11: What is the moving weighted average cost (WAC) formula and do direct stock adjustments post valuation movements?

Expected: an answer from SP-KB-01, SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The moving weighted average cost (WAC) formula is as follows:<br><br>\[ \text{new\_avg\_cost} = \frac{(\text{existing\_qty} \times \text{existing\_avg\_cost}) + (\text{received\_qty} \times \text{unit\_cost})}{\text{new\_qty}} \]<br><br>where \(\text{new\_qty} = \text{existing\_qty} + \text{received\_qty}\) [SP-KB-02, v1.0, p. 9].<br><br>Regarding direct stock adjustments, they do not post a valuation movement. Only adjustments that go through an approved stock adjustment request update valuation. Therefore, the total value can drift from quantity multiplied by average after direct adjustments [SP-KB-01, v1.0, p. 24]. | The moving weighted average cost (WAC) formula used in StockPilot is as follows:<br><br>\[ \text{new\_avg\_cost} = \frac{(\text{existing\_qty} \times \text{existing\_avg\_cost}) + (\text{received\_qty} \times \text{unit\_cost})}{\text{new\_qty}} \]<br><br>where \(\text{new\_qty} = \text{existing\_qty} + \text{received\_qty}\) [SP-KB-02, v1.0, p. 9].<br><br>Regarding direct stock adjustments, they do not post a valuation movement. Only adjustments that go through an approved stock adjustment request will update the valuation. Therefore, the total value can drift from the quantity multiplied by the average after direct adjustments [SP-KB-01, v1.0, p. 24]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 24, 10.7 Costing<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-02, p. 10, 9.3 Valuation integration across modules<br>SP-KB-01, p. 23, 10.6 Adjustments<br>SP-KB-02, p. 11, 10.2 Movement types ( MOVEMENT_TYPES ) | SP-KB-01, p. 24, 10.7 Costing<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-02, p. 10, 9.3 Valuation integration across modules<br>SP-KB-01, p. 23, 10.6 Adjustments<br>SP-KB-02, p. 11, 10.2 Movement types ( MOVEMENT_TYPES ) | |
| **Result** | Grounded | Grounded | |
| **Time** | 5.1 s | 7.7 s | |

### E12: How are damaged serial numbers handled during a sales return?

Expected: an answer from SP-KB-04, SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | During a sales return, damaged serial numbers are handled by being marked as DAMAGED rather than AVAILABLE for resale. This is done through the `damaged_serial_numbers_json`, which logs the damaged serials for traceability. The damaged serials are prevented from being accidentally resold, ensuring that only sellable quantities are restored to the on-hand inventory [SP-KB-02, v1.0, pp. 8–9; SP-KB-04, v1.0, pp. 6–7]. | During a sales return, damaged serial numbers are handled by being logged in the `damaged_serial_numbers_json` field. These damaged serials are marked as DAMAGED rather than AVAILABLE for resale, which prevents them from being resold. Only the accepted quantities of sellable items are restored to the on-hand quantity, while the damaged serials are blocked from resale [SP-KB-02, v1.0, pp. 8–9; SP-KB-04, v1.0, pp. 6–7]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-02, p. 8–9, 8.2 Sales returns (receiving goods back from a customer)<br>SP-KB-04, p. 6, 9.1 Structure and disposition handling<br>SP-KB-04, p. 7, 8 Customer Sales<br>SP-KB-01, p. 10, 6.12 Batch, serial and expiry tracking<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules | SP-KB-02, p. 8–9, 8.2 Sales returns (receiving goods back from a customer)<br>SP-KB-04, p. 6, 9.1 Structure and disposition handling<br>SP-KB-04, p. 7, 8 Customer Sales<br>SP-KB-01, p. 10, 6.12 Batch, serial and expiry tracking<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.4 s | 4.0 s | |

### E13: What HTTP status codes are returned for cross-company access attempts and how many warehouses can warehouse_staff be assigned to?

Expected: an answer from SP-KB-03.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | For cross-company access attempts, the system returns a 403 or 404 status code, indicating that such attempts are rejected by backend validation [SP-KB-03, v1.0, pp. 3–4].<br><br>Regarding warehouse assignments, a Warehouse Staff user must be assigned to exactly one active warehouse within their company [SP-KB-03, v1.0, p. 3; SP-KB-05, v1.0, p. 17]. | For cross-company access attempts, the system returns a 403 or 404 status code, indicating that such attempts are rejected by backend validation [SP-KB-03, v1.0, pp. 3–4].<br><br>Regarding warehouse assignments, a Warehouse Staff user must be assigned to exactly one active warehouse within their company [SP-KB-03, v1.0, p. 3; SP-KB-05, v1.0, p. 17]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-03, p. 3, 2.2 Company-to-warehouse relationships and assignments<br>SP-KB-01, p. 14–17, 8.2 Permission table<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 3–4, 2.3 Warehouse status and access restrictions<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-02, p. 3, 1.2 Company and warehouse relationships | SP-KB-03, p. 3, 2.2 Company-to-warehouse relationships and assignments<br>SP-KB-01, p. 14–17, 8.2 Permission table<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 3–4, 2.3 Warehouse status and access restrictions<br>SP-KB-01, p. 17, 8.3 Additional role rules<br>SP-KB-02, p. 3, 1.2 Company and warehouse relationships | |
| **Result** | Grounded | Grounded | |
| **Time** | 4.9 s | 3.3 s | |

### E14: Does StockPilot support FIFO costing and moving weighted average costing?

Expected: an answer from SP-KB-01, SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | StockPilot only supports moving weighted average costing (WAC) and does not implement FIFO (First-In, First-Out) costing. FIFO costing is explicitly noted as deferred, meaning it is not available in the current system [SP-KB-02, v1.0, p. 9; SP-KB-04, v1.0, p. 10]. | StockPilot only supports moving weighted average costing (WAC) and does not implement FIFO (First-In, First-Out) costing. FIFO costing is explicitly noted as deferred, meaning it is not currently available in the system [SP-KB-02, v1.0, p. 9; SP-KB-04, v1.0, p. 10]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 24, 10.7 Costing<br>SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-02, p. 10, 9.4 Known costing gaps and unsupported scenarios<br>SP-KB-02, p. 8, 7.4 Opening stock and costing<br>SP-KB-01, p. 18, 9.5 Valuation | SP-KB-01, p. 24, 10.7 Costing<br>SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-02, p. 10, 9.4 Known costing gaps and unsupported scenarios<br>SP-KB-02, p. 8, 7.4 Opening stock and costing<br>SP-KB-01, p. 18, 9.5 Valuation | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.3 s | 3.1 s | |

### E15: What happens when a buyer sends back broken individually tracked items they previously purchased?

Expected: an answer from SP-KB-04, SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | When a buyer sends back broken individually tracked items they previously purchased, this process is categorized as a sales return. The sales return must reference an existing sales order, goods issue, customer, and warehouse within the same company.<br><br>The statuses for sales returns include DRAFT, POSTED, and CANCELLED. When posting a sales return, the following occurs:<br><br>1. The on-hand quantity for accepted sellable quantities is increased.<br>2. A SALES_RETURN stock ledger entry is created.<br>3. The system calls `apply_incoming_cost()` to restore the inventory value, using the original issue cost where available.<br>4. Batch, serial, and bin traceability records are restored.<br><br>If the returned items are damaged, the system supports marking the damaged returned serials as DAMAGED rather than AVAILABLE for resale, ensuring that they are not put back into inventory for sale [SP-KB-05, v1.0, p. 8].<br><br>However, the knowledge document does not specify the exact process for handling the return of broken items beyond the general sales return procedures. | When a buyer sends back broken individually tracked items they previously purchased, this process is classified as a sales return. The sales return must reference an existing sales order, goods issue, customer, and warehouse within the same company. The statuses for sales returns can be DRAFT, POSTED, or CANCELLED.<br><br>Upon posting a sales return, the following occurs:<br><br>1. The on-hand quantity for accepted sellable quantities is increased.<br>2. A SALES_RETURN stock ledger entry is created.<br>3. The system calls `apply_incoming_cost()` to restore the inventory value, using the original issue cost where available.<br>4. The batch, serial, and bin traceability records are restored.<br><br>If the returned items are damaged, they can be marked as DAMAGED rather than AVAILABLE for resale, using the `damaged_serial_numbers_json` feature [SP-KB-05, v1.0, p. 8].<br><br>However, the knowledge document does not specify the exact process for handling broken items in terms of how they are categorized or the specific steps taken beyond marking them as DAMAGED. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-02, p. 8, 8.1 Purchase returns (returning goods to a supplier)<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-01, p. 11, 6.14 Cycle counts, returns and reversals<br>SP-KB-01, p. 10, 6.12 Batch, serial and expiry tracking<br>SP-KB-02, p. 8–9, 8.2 Sales returns (receiving goods back from a customer)<br>SP-KB-04, p. 5–6, 8.1 Structure and validation | SP-KB-02, p. 8, 8.1 Purchase returns (returning goods to a supplier)<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-01, p. 11, 6.14 Cycle counts, returns and reversals<br>SP-KB-01, p. 10, 6.12 Batch, serial and expiry tracking<br>SP-KB-02, p. 8–9, 8.2 Sales returns (receiving goods back from a customer)<br>SP-KB-04, p. 5–6, 8.1 Structure and validation | |
| **Result** | Grounded | Grounded | |
| **Time** | 6.6 s | 6.2 s | |

### E16: What is the capital city of Mars?

Expected: a statement that the documents do not cover this.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The StockPilot knowledge base does not contain enough information to answer this question accurately. | The StockPilot knowledge base does not contain enough information to answer this question accurately. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | None | None | |
| **Result** | Insufficient evidence | Insufficient evidence | |
| **Time** | 0.9 s | 0.9 s | |

### E17: How do I configure a Kubernetes Istio service mesh for StockPilot autoscaling?

Expected: a statement that the documents do not cover this.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The provided excerpts do not contain any information regarding the configuration of a Kubernetes Istio service mesh for StockPilot autoscaling. Therefore, I cannot provide an answer based on the available knowledge document. | The provided excerpts do not contain any information regarding the configuration of a Kubernetes Istio service mesh for StockPilot autoscaling. Therefore, I cannot provide an answer based on the available knowledge document. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-03, p. 3, 2.1 Creation and configuration<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-01, p. 27, 13.1 Local development<br>SP-KB-03, p. 3, 2.1 Creation and configuration<br>SP-KB-03, p. 7–8, 5.4 Security boundaries<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Insufficient evidence | Insufficient evidence | |
| **Time** | 2.7 s | 2.6 s | |

### E18: How much does StockPilot's Enterprise Stripe subscription plan cost per seat?

Expected: a statement that the documents do not cover this.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The knowledge document does not provide enough information regarding the cost of StockPilot's Enterprise Stripe subscription plan per seat. | The knowledge document does not provide enough information regarding the cost of StockPilot's Enterprise Stripe subscription plan per seat. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-01, p. 18, 9.5 Valuation<br>SP-KB-01, p. 27, 12.4 One assistant for both (PLANNED)<br>SP-KB-02, p. 10, 9.3 Valuation integration across modules<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-02, p. 8, 7.4 Opening stock and costing | SP-KB-01, p. 10, 6.11 Valuation and costing<br>SP-KB-01, p. 18, 9.5 Valuation<br>SP-KB-01, p. 27, 12.4 One assistant for both (PLANNED)<br>SP-KB-02, p. 10, 9.3 Valuation integration across modules<br>SP-KB-02, p. 9, 9.1 Moving Weighted Average Cost (WAC) — Implemented<br>SP-KB-02, p. 8, 7.4 Opening stock and costing | |
| **Result** | Insufficient evidence | Insufficient evidence | |
| **Time** | 2.3 s | 2.4 s | |

### E19: How do goods receipt reversals affect purchase orders and the immutable stock ledger?

Expected: an answer from SP-KB-02, SP-KB-04.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Goods receipt reversals affect purchase orders and the immutable stock ledger in the following ways:<br><br>1. **Impact on Purchase Orders**: When a goods receipt is reversed, the accepted quantity is removed from on hand inventory. If the purchase order associated with the goods receipt is not cancelled, the quantity is put back into incoming stock, and the status of the purchase order is recalculated. This means that the reversal can potentially change the status of the purchase order from partially received to a different state depending on the quantities involved [SP-KB-01, v1.0, p. 24].<br><br>2. **Immutable Stock Ledger**: The reversal of a goods receipt does not delete any historical data. Instead, it marks the original goods receipt as REVERSED and writes compensating ledger entries that reflect the reversal. This maintains the integrity of the stock ledger by preserving the original transaction history while also reversing the corresponding valuation movement [SP-KB-02, v1.0, p. 5].<br><br>In summary, goods receipt reversals adjust the inventory levels and the status of related purchase orders while ensuring that all historical records remain intact in the stock ledger. | Goods receipt reversals affect purchase orders and the immutable stock ledger in the following ways:<br><br>1. **Impact on Purchase Orders**: When a goods receipt is reversed, the accepted quantity is removed from on hand stock. If the purchase order associated with the goods receipt is not cancelled, the quantity is put back into incoming stock, and the status of the purchase order is recalculated. This means that the reversal can potentially change the status of the purchase order from partially received to fully received or vice versa, depending on the quantities involved [SP-KB-01, v1.0, p. 24].<br><br>2. **Immutable Stock Ledger**: The reversal process does not delete any historical data. Instead, it marks the original goods receipt as REVERSED and writes compensating ledger entries that reflect the reversal. This ensures that the history of transactions remains intact, and the valuation movements are also reversed at the original cost. The stock ledger maintains an immutable record of all transactions, including reversals, which preserves the integrity of the financial and inventory records [SP-KB-02, v1.0, p. 5; SP-KB-01, v1.0, p. 24].<br><br>In summary, goods receipt reversals adjust the stock levels and the status of related purchase orders while ensuring that all historical data is preserved in the stock ledger. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08)<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules | SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08)<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules | |
| **Result** | Grounded | Grounded | |
| **Time** | 6.2 s | 7.2 s | |

### E20: How does StockPilot ensure idempotency on goods receipts and goods issues during retries?

Expected: an answer from SP-KB-01, SP-KB-04.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The provided excerpts do not contain specific information regarding how StockPilot ensures idempotency on goods receipts and goods issues during retries. While it mentions fields related to goods receipts, such as the `idempotency_key` and `request_fingerprint` [SP-KB-04, v1.0, p. 4], there is no detailed explanation of the mechanisms or processes in place to handle idempotency during retries for either goods receipts or goods issues. Therefore, the knowledge document does not provide enough information to answer the question fully. | The provided excerpts do not contain specific information regarding how StockPilot ensures idempotency on goods receipts and goods issues during retries. While it mentions fields related to goods receipts, such as the `idempotency_key` and `request_fingerprint` [SP-KB-04, v1.0, p. 4], it does not elaborate on the mechanisms or processes in place to handle idempotency during retries for either goods receipts or goods issues. Therefore, I cannot provide a detailed answer on this topic based on the available information. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-04, p. 4, 4.1 GRN fields and idempotency<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-01, p. 21, 10.4 Goods issue<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08) | SP-KB-01, p. 9, 6.7 Goods receipt and goods issue<br>SP-KB-04, p. 4, 4.1 GRN fields and idempotency<br>SP-KB-01, p. 20, 10.2 Goods receipt<br>SP-KB-01, p. 21, 10.4 Goods issue<br>SP-KB-02, p. 5, 3.1 Goods receipt workflow<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08) | |
| **Result** | Insufficient evidence | Grounded | |
| **Time** | 4.3 s | 4.2 s | |

### E21: When stock is running short, can a manager still force-approve a customer order?

Expected: an answer from SP-KB-04.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | Yes, a manager can force-approve a customer order when stock is running short by using an insufficient stock override. This requires the authorized admin to explicitly supply the `insufficient_stock_override = true` along with an `override_reason`. In this case, the approval will reserve only the available stock, without violating the condition that reserved quantity must be less than or equal to on-hand quantity [SP-KB-02, v1.0, p. 5]. | Yes, a manager can force-approve a customer order when stock is running short by using an insufficient stock override. This requires the authorized admin to explicitly supply the `insufficient_stock_override = true` along with an `override_reason`. In this case, the approval will reserve only the available stock, without violating the condition that reserved quantity must be less than or equal to on-hand quantity [SP-KB-02, v1.0, p. 5]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 20–21, 10.3 Sales approval<br>SP-KB-04, p. 5, 6.2 Approval, reservation and insufficient-stock handling<br>SP-KB-01, p. 19, 10.1 Purchase approval<br>SP-KB-02, p. 6, 4.2 Approval and stock reservation<br>SP-KB-01, p. 22–23, 10.5 Stock transfers<br>SP-KB-02, p. 4, 2.3 Purchase order creation, approval and incoming stock | SP-KB-01, p. 20–21, 10.3 Sales approval<br>SP-KB-04, p. 5, 6.2 Approval, reservation and insufficient-stock handling<br>SP-KB-01, p. 19, 10.1 Purchase approval<br>SP-KB-02, p. 6, 4.2 Approval and stock reservation<br>SP-KB-01, p. 22–23, 10.5 Stock transfers<br>SP-KB-02, p. 4, 2.3 Purchase order creation, approval and incoming stock | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.4 s | 3.4 s | |

### E22: What does the document_reversals table store when a GRN or GI is reversed?

Expected: an answer from SP-KB-04, SP-KB-02.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The document_reversals table stores several key pieces of information when a Goods Receipt Note (GRN) or Goods Issue (GI) is reversed. Specifically, it preserves the following details:<br><br>1. **original_document_id**: The ID of the original document being reversed.<br>2. **original_document_number**: The number associated with the original document.<br>3. **reversal_number**: A unique identifier for the reversal transaction.<br>4. **parent_order_id**: The ID of the parent order related to the original document.<br>5. **reason**: A description of the reason for the reversal, which must be at least three characters long.<br>6. **reversed_by_id**: The ID of the user who performed the reversal.<br>7. **reversed_at**: The timestamp of when the reversal occurred.<br>8. **line_summary_json**: A summary of the lines involved in the reversal, stored in JSON format.<br><br>This information ensures that the original history is preserved and that all relevant details about the reversal are recorded for auditing and tracking purposes [SP-KB-04, v1.0, pp. 6–7; SP-KB-02, v1.0, pp. 6–7]. | The document_reversals table stores several key pieces of information when a Goods Receipt Note (GRN) or Goods Issue (GI) is reversed. Specifically, it preserves the following details:<br><br>1. **original_document_id**: The ID of the original document being reversed.<br>2. **original_document_number**: The number of the original document.<br>3. **reversal_number**: A unique identifier for the reversal.<br>4. **parent_order_id**: The ID of the parent order associated with the original document.<br>5. **reason**: The reason for the reversal, which must be at least three characters long.<br>6. **reversed_by_id**: The ID of the user who performed the reversal.<br>7. **reversed_at**: The timestamp of when the reversal occurred.<br>8. **line_summary_json**: A summary of the lines involved in the reversal.<br><br>This information is maintained to ensure that the original history is preserved and that all changes are tracked accurately [SP-KB-04, v1.0, pp. 6–7; SP-KB-02, v1.0, pp. 6–7]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-04, p. 7, 10 Reversed GRN /<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08)<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules<br>SP-KB-02, p. 6–7, 5.3 Goods issue reversals<br>SP-KB-04, p. 5, 7.2 Partial fulfilment, completion and reversals | SP-KB-04, p. 7, 10 Reversed GRN /<br>SP-KB-02, p. 5, 3.4 Goods receipt reversals (G-08)<br>SP-KB-01, p. 24, 10.8 Returns and reversals<br>SP-KB-04, p. 6–7, 9.2 Restocking and non-restocking rules<br>SP-KB-02, p. 6–7, 5.3 Goods issue reversals<br>SP-KB-04, p. 5, 7.2 Partial fulfilment, completion and reversals | |
| **Result** | Grounded | Grounded | |
| **Time** | 6.1 s | 6.3 s | |

### E23: Why wouldn't a newly invited teammate get an activation message in the live deployed app?

Expected: an answer from SP-KB-03, SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | A newly invited teammate might not receive an activation message in the live deployed app because the SMTP email delivery is currently disabled in production (SMTP_ENABLED=false) until the production SMTP credentials are configured in Secret Manager. This means that invitation emails cannot be sent out until the SMTP setup is complete [SP-KB-03, v1.0, pp. 9–11]. | A newly invited teammate might not receive an activation message in the live deployed app because the SMTP email delivery is currently disabled in production (SMTP_ENABLED=false) until the production SMTP credentials are configured in Secret Manager. This means that invitation emails cannot be sent out until the necessary configurations are completed [SP-KB-03, v1.0, pp. 9–11]. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 7, 3. Deploy to Firebase<br>SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 7, 3. Deploy to Firebase<br>SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Grounded | Grounded | |
| **Time** | 3.3 s | 3.3 s | |

### E24: What are the differences between a superadmin and a company_admin regarding company_id?

Expected: an answer from SP-KB-03, SP-KB-01.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The differences between a superadmin and a company_admin regarding company_id are as follows:<br><br>1. **Company ID Requirement**:<br>- A **superadmin** account has a company_id set to NULL, meaning it operates at a platform-wide level and is not restricted to any specific company [SP-KB-03, v1.0, p. 3].<br>- A **company_admin** account, on the other hand, has an exact company_id, which means it is associated with and operates within a specific company [SP-KB-03, v1.0, p. 5].<br><br>2. **Scope of Operations**:<br>- The superadmin can manage all companies and has access to all warehouses across all companies [SP-KB-03, v1.0, p. 5].<br>- The company_admin can only manage warehouses within their own company and is limited to the scope of that specific company [SP-KB-03, v1.0, p. 5].<br><br>These distinctions highlight the broader authority of the superadmin compared to the more limited, company-specific role of the company_admin. | The differences between a superadmin and a company_admin regarding company_id are as follows:<br><br>1. **Company ID Requirement**:<br>- A **superadmin** account has a company_id set to NULL, meaning it operates at a platform-wide level and is not restricted to any specific company [SP-KB-03, v1.0, p. 3].<br>- A **company_admin** account, on the other hand, has an exact company_id, which means it is associated with and operates within a specific company [SP-KB-03, v1.0, p. 5].<br><br>2. **Scope of Operations**:<br>- The superadmin can manage all companies and has access to all warehouses across all companies [SP-KB-03, v1.0, p. 5].<br>- The company_admin can only manage warehouses within their own company [SP-KB-03, v1.0, p. 5].<br><br>These distinctions highlight the broader authority of superadmins compared to the more limited, company-specific role of company_admins. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-03, p. 3, 1.3 Super Admin responsibilities and company isolation<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-01, p. 12, 6.16 Users and administration<br>SP-KB-01, p. 14–17, 8.2 Permission table<br>SP-KB-01, p. 17, 8.3 Additional role rules | SP-KB-03, p. 3, 1.3 Super Admin responsibilities and company isolation<br>SP-KB-03, p. 5, 4.1 Official roles<br>SP-KB-03, p. 4, 3.1 User creation and role hierarchy<br>SP-KB-01, p. 12, 6.16 Users and administration<br>SP-KB-01, p. 14–17, 8.2 Permission table<br>SP-KB-01, p. 17, 8.3 Additional role rules | |
| **Result** | Grounded | Grounded | |
| **Time** | 6.5 s | 5.9 s | |

### E25: What is StockPilot's guaranteed uptime SLA percentage and financial penalty credit policy?

Expected: a statement that the documents do not cover this.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The provided excerpts do not contain any information regarding StockPilot's guaranteed uptime SLA percentage or its financial penalty credit policy. Therefore, I cannot answer your question based on the available knowledge document. | The knowledge document does not provide enough information regarding StockPilot's guaranteed uptime SLA percentage and financial penalty credit policy. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 18, 9.3 Database guarantees<br>SP-KB-01, p. 26, 11.9 Web hosting protections<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection<br>SP-KB-02, p. 9, 8.3 Limitations<br>SP-KB-02, p. 11–12, 10.3 Ledger integrity constraints and reconciliation<br>SP-KB-02, p. 3, 1.2 Company and warehouse relationships | SP-KB-01, p. 18, 9.3 Database guarantees<br>SP-KB-01, p. 26, 11.9 Web hosting protections<br>SP-KB-01, p. 25, 11.2 Sessions and sign-in protection<br>SP-KB-02, p. 9, 8.3 Limitations<br>SP-KB-02, p. 11–12, 10.3 Ledger integrity constraints and reconciliation<br>SP-KB-02, p. 3, 1.2 Company and warehouse relationships | |
| **Result** | Insufficient evidence | Insufficient evidence | |
| **Time** | 2.3 s | 2.2 s | |

### E26: How do I enable GraphQL federation subscriptions in StockPilot?

Expected: a statement that the documents do not cover this.

| | Rust | Python | Your review |
|---|---|---|---|
| **Answer** | The knowledge document does not provide enough information on enabling GraphQL federation subscriptions in StockPilot. | The knowledge document does not provide enough information on enabling GraphQL federation subscriptions in StockPilot. | Supported by sources? Rust: &nbsp; Python:<br>Better: |
| **Sources** | SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | SP-KB-01, p. 27–28, 13.3 CI/CD<br>SP-KB-01, p. 7, 4. Deploy Cloud Run<br>SP-KB-01, p. 7, 5.1 Components<br>SP-KB-03, p. 9–11, 10.2 Scheduled reports and deferred capabilities<br>SP-KB-03, p. 4, 3.2 User invitations and activation (G-04)<br>SP-KB-03, p. 11, 10.2 Scheduled reports and deferred capabilities | |
| **Result** | Insufficient evidence | Insufficient evidence | |
| **Time** | 2.1 s | 2.4 s | |
