# 01 — StockPilot System Overview

## 1. Document information

| Field | Value |
| --- | --- |
| Title | 01 — StockPilot System Overview |
| Document ID | SP-KB-01 |
| Version | 1.0 |
| Date | 24 December 2026 |
| Status | Published |
| Audience | New developers, administrators, support staff and AI assistants that answer questions about StockPilot |
| Author | StockPilot AI |
| Source of truth | The StockPilot application code (backend, frontend, database migrations and deployment configuration) as of version 1.0 of this document |

This document is the first entry in the StockPilot AI knowledge base. It describes what StockPilot does today, as confirmed in the application code. Where this document describes something that is not built yet, the text says so with one of these labels:

- **Implemented**: the behaviour exists in the code and is enforced by the backend.
- **Partly configured**: the code exists, but production does not have everything it needs to work fully.
- **Deferred**: the feature does not exist yet and no work on it is present in the code.
- **Planned**: the feature is on the roadmap. Nothing about it exists in the code.
- **Unverified**: the behaviour could not be confirmed from the code.

## 2. Introduction

### 2.1 What StockPilot is

StockPilot (product name "StockPilot AI") is a web-based, multi-company, multi-warehouse inventory management platform. One StockPilot installation serves many companies. Each company manages its own products, warehouses, suppliers, customers, orders and stock, and cannot see the data of any other company.

### 2.2 Problems StockPilot solves

- **Stock figures that cannot be trusted.** StockPilot changes stock only through recorded documents, such as goods receipts, goods issues, transfers and approved adjustments. Every change writes a permanent line in the stock ledger.
- **Stock promised twice.** StockPilot reserves stock for approved sales orders, so the same units cannot be sold to two customers.
- **No visibility across sites.** StockPilot shows stock per warehouse and in total, including stock that is on order and stock that is moving between warehouses.
- **Uncontrolled changes.** StockPilot separates who may create a document from who may approve it, and records every important action in an audit log.
- **Unknown stock value.** StockPilot keeps a moving weighted average cost for each product in each warehouse.

### 2.3 Objectives

1. Keep one accurate, auditable record of stock for every product in every warehouse.
2. Support the full purchasing, sales and inter-warehouse transfer cycles, with approval steps.
3. Keep each company's data separate and let each user act only within their role and assigned warehouses.
4. Provide reports, exports and documents that staff can act on.

### 2.4 Typical use cases

- A Company Admin sets up warehouses, products, suppliers and customers, then invites staff.
- A Warehouse Manager raises a purchase order. A Company Admin approves it. Warehouse Staff receive the goods when they arrive.
- A Warehouse Manager raises a sales order. A Company Admin approves it, which reserves stock. Warehouse Staff issue the goods.
- A Warehouse Manager moves stock from one warehouse to another with a stock transfer.
- A Warehouse Manager runs a cycle count. Differences become stock adjustment requests that another authorised person must approve.
- A Company Admin reviews stock value, low stock alerts and reports.

## 3. Platform overview

### 3.1 Structure of the platform

StockPilot has three levels:

1. **Platform.** One StockPilot installation. The Super Admin role works at this level and can manage every company.
2. **Company (tenant).** A business that uses StockPilot. Almost every record in StockPilot belongs to exactly one company.
3. **Warehouse.** A physical site that belongs to one company. Stock balances, orders, transfers and counts are recorded per warehouse.

### 3.2 Companies and warehouses

A company has a code, a name, contact details and an active flag. Only the Super Admin can create, edit, deactivate or delete a company. When a company is deactivated, its users can no longer sign in and their sessions stop working. Deleting a company removes all of its data in one transaction, requires the exact company name as confirmation, and leaves a platform-level deletion audit record.

A warehouse has a code, a name, an address, a description and an active flag. Company Admins and the Super Admin manage warehouses. Inactive warehouses cannot receive new stock movements or new user assignments.

Each company also has company settings: base currency, time zone, fiscal year start month, a default warehouse, the negative stock policy (currently only "BLOCK") and the document number prefixes for purchase orders, sales orders and stock transfers.

### 3.3 How users work in StockPilot

Every user signs in with an email address and password. Each user has one role:

| Role name in the app | Role code | Scope |
| --- | --- | --- |
| Super Admin | `superadmin` | The whole platform. Not tied to a company. |
| Company Admin | `company_admin` | One company, all of its warehouses. |
| Warehouse Manager | `warehouse_manager` | One company, one or more assigned warehouses. |
| Warehouse Staff | `warehouse_staff` | One company, exactly one assigned warehouse. |

After signing in, users land on the Overview page (the dashboard). A sidebar groups the pages into Core, Operations and Administration. The sidebar hides pages a role cannot use, but the backend checks permissions on every request regardless of what the screen shows. A warehouse switcher in the top bar lets users focus on one warehouse; the backend still limits Warehouse Managers and Warehouse Staff to their assigned warehouses.

## 4. Technology stack

The table below lists each technology and what it actually does in StockPilot.

| Technology | Role in StockPilot |
| --- | --- |
| React 18 | Builds the single-page web interface: pages, dialogs, tables and forms. |
| TypeScript 5 | Types the frontend code, including the request and response shapes of the API. |
| Vite 6 | Runs the local development server and builds the production bundle. Vitest runs the frontend tests. |
| React Router 6 | Maps browser addresses such as `/dashboard/purchase-orders` to pages. |
| Python 3.13 | Language of the backend service. |
| FastAPI | Provides the REST API under `/api/v1`, validates requests with Pydantic, and enforces sign-in, CSRF and role checks through dependencies. |
| SQLAlchemy 2 and Alembic | SQLAlchemy maps database tables to Python models and runs queries. Alembic applies the database schema through numbered migrations (0001 to 0029 at the time of writing). |
| PostgreSQL on Neon | Production database. Holds all company data, sessions, the stock ledger and the audit log. Database constraints and row locks protect stock figures. The automated tests use SQLite instead. |
| Argon2id | Hashes user passwords. |
| Google Cloud Run | Runs the backend as a container built from `backend/Dockerfile`. |
| Firebase Hosting | Serves the built frontend, adds security headers, and forwards every request under `/api/` to the Cloud Run backend so the browser sees one site. |
| GitHub Actions | On every push to `main`, runs the backend tests and deploys the backend to Cloud Run, and runs the frontend tests and build and deploys the frontend to Firebase Hosting. |
| Docker Compose | Local development only: a PostgreSQL database and a Mailpit mail catcher, both reachable only from the developer's own machine. |

Rust is not used anywhere in StockPilot today. The roadmap reserves Rust for a future MCP server (see section 12).

## 5. System architecture

### 5.1 Components

StockPilot has four main parts:

- **Frontend.** A React single-page application served by Firebase Hosting. The frontend holds no database credentials or secrets. It calls the backend over HTTPS with JSON and sends cookies with every request.
- **Backend API.** A FastAPI service on Cloud Run. The backend owns all business rules: permissions, tenant isolation, stock calculations, status changes and costing.
- **Database.** PostgreSQL on Neon. The database enforces non-negative stock, valid statuses, unique document numbers and company-consistent references through constraints.
- **CI/CD.** GitHub Actions workflows that test, build and deploy the frontend and backend separately.

### 5.2 Architecture diagram

<!-- diagram: architecture -->
```text
Browser (React SPA)
   |  HTTPS, same site
   v
Firebase Hosting --(static files)--> browser
   |  /api/** forwarded
   v
Cloud Run: FastAPI backend (/api/v1)
   |  SQLAlchemy over TLS
   v
PostgreSQL on Neon

GitHub Actions: test -> build -> deploy backend to Cloud Run
GitHub Actions: test -> build -> deploy frontend to Firebase Hosting
```

The StockPilot architecture diagram shows the browser loading the React application from Firebase Hosting. Every API call from the browser goes to the same site under `/api/`, and Firebase Hosting forwards those calls to the FastAPI backend on Cloud Run. Only the backend talks to the PostgreSQL database on Neon. GitHub Actions deploys the backend and the frontend independently.

### 5.3 API

The StockPilot API is a REST API under the prefix `/api/v1`. It has 34 route groups and about 230 endpoints. Main groups: authentication and sessions, password reset, invitations, users, companies, warehouses, categories, products and product images, suppliers, supplier catalogue, customers, inventory, adjustment requests, cycle counts, purchase orders and goods receipts, sales orders and goods issues, stock transfers, returns, reversals, valuation, reports, report schedules and exchange rates, document PDFs, batch and serial tracking, zones and bins, bulk imports, notifications, global search, audit logs, company settings and a health check. Interactive API documentation is turned off in production.

Write endpoints accept an optional `Idempotency-Key` header on posting operations such as goods receipts, goods issues, dispatches, transfer receipts, opening stock and adjustments. A repeated request with the same key returns the original result instead of posting twice. Every response carries an `X-Request-ID` header, which is also stored on audit events.

### 5.4 Sessions

StockPilot uses server-side sessions, not tokens stored in the browser. When a user signs in, the backend creates a session row that stores only a hash of a random session token, plus a CSRF token. The browser receives the session token in an HttpOnly cookie that page scripts cannot read, and the CSRF token in a separate readable cookie and in the response body. A session ends when it expires, when the user signs out or revokes it, when the user's password changes, or when the user or the user's company is deactivated. Section 11 describes session security in more detail.

### 5.5 Deployment

The backend runs on Cloud Run as a container. The frontend is a static bundle on Firebase Hosting. Because Firebase Hosting forwards `/api/**` to Cloud Run, the frontend and the API share one site, and in production the session cookie uses the name that Firebase Hosting forwards. Section 13 describes environments and CI/CD.

## 6. Core modules

This section describes each StockPilot module, what it is for and how it connects to other modules. All modules are **Implemented** unless a label says otherwise.

### 6.1 Dashboard (Overview)

The Overview page is the landing page after sign-in. It shows what needs action first, then stock alerts, then charts, using the overview report from the Reports module. The Super Admin can choose which company to view.

### 6.2 Products and categories

**Categories** group products in a tree: a category can have a parent category. Categories have a code, a name, a description and an active flag. Company Admins and the Super Admin can create, edit, move, deactivate and delete categories. Every role can view them.

**Products** have a SKU, a name, a description, a category, a unit of measure, a barcode, an optional image and an active flag. StockPilot can generate a SKU. Each product has three optional tracking flags: track batches, track serial numbers and track expiry. Units of measure are either discrete (such as pieces, boxes or cartons, which reject fractional quantities) or measurable. Inactive products cannot be ordered, transferred or moved. Company Admins and the Super Admin manage products. Every role can view them.

### 6.3 Warehouses

Warehouses are described in section 3.2. Warehouse Managers and Warehouse Staff see only the warehouses assigned to them. Physical zones and bins inside a warehouse are a separate module (section 6.15).

### 6.4 Suppliers, supplier catalogue and customers

**Suppliers** hold contact, address and tax details. **The supplier catalogue** links a supplier to a product with the supplier's own SKU, a unit price and currency, a minimum order quantity, a lead time in days and a preferred-supplier flag. Company Admins and the Super Admin manage both. Warehouse Managers can view them. Warehouse Staff cannot see suppliers or the supplier catalogue.

**Customers** hold contact details, billing and shipping addresses and tax details. Company Admins and the Super Admin manage customers. Every role can view customers.

### 6.5 Purchasing

Purchase orders buy stock from a supplier into one warehouse. A purchase order has lines with product, quantity, unit price, discount and tax, and moves through the statuses `DRAFT`, `SUBMITTED`, `APPROVED`, `PARTIALLY_RECEIVED`, `FULLY_RECEIVED` and `CANCELLED`. Approval adds the ordered quantity to incoming stock. Purchasing feeds goods receipt (section 6.7), the inventory balance, valuation and the purchase reports. The full rules are in section 10.1.

### 6.6 Sales

Sales orders sell stock from one warehouse to a customer. They move through `DRAFT`, `SUBMITTED`, `APPROVED`, `PARTIALLY_FULFILLED`, `FULLY_FULFILLED` and `CANCELLED`. Approval reserves stock. Sales feeds goods issue (section 6.7), the reserved quantity, cost of goods sold and the sales reports. The full rules are in section 10.3.

### 6.7 Goods receipt and goods issue

A **goods receipt** (GRN) records goods arriving against an approved purchase order. Each line splits the delivered quantity into accepted and rejected. Only accepted quantity enters stock. A **goods issue** records goods leaving against an approved sales order. Both documents are posted immediately, write stock ledger lines, update valuation, and can produce a PDF. Both can be fully reversed (section 6.14). Receipt and issue lines can also carry a batch number, serial numbers and a bin through the API.

### 6.8 Inventory and the stock ledger

The inventory module keeps one balance row for each product in each warehouse and a permanent stock ledger. It offers a summary, a list of balances, a product view, a warehouse view, a balance detail with recent movements, the ledger, and reconciliation checks that compare balances with the ledger and with open orders. Section 9 explains the quantities and formulas.

### 6.9 Stock transfers

Stock transfers move stock from a source warehouse to a different destination warehouse in the same company. They use the statuses `DRAFT`, `SUBMITTED`, `APPROVED`, `PARTIALLY_RECEIVED`, `FULLY_RECEIVED` and `CANCELLED`, with separate dispatch and receipt documents. Stock that has been dispatched but not yet received is "in transit". The full rules are in section 10.5.

### 6.10 Adjustments

StockPilot has three ways to correct stock:

- **Opening stock** records the first quantity of a product in a warehouse. Company Admin and Super Admin only.
- **Direct stock adjustments** increase or decrease stock immediately with a reason code. Super Admin, Company Admin and Warehouse Manager.
- **Stock adjustment requests** ask for an increase or decrease that a different, authorised user must approve before stock changes. Any role can submit a request for a warehouse it can access.

Section 10.6 gives the rules.

### 6.11 Valuation and costing

StockPilot values stock with a **moving weighted average cost** per product per warehouse. Receipts update the average; issues use the current average. Stock that existed before costing has no value until a Company Admin or the Super Admin sets an opening unit cost once. The Valuation page shows quantity, average cost and total value, and lists valuation movements. Section 10.7 gives the formulas. First-in, first-out (FIFO) costing is **Deferred**.

### 6.12 Batch, serial and expiry tracking

The Batches & Serials page tracks batches (lots) with manufacturing and expiry dates, and individual serial numbers. Batch statuses are `ACTIVE`, `QUARANTINE`, `EXPIRED` and `DEPLETED`. Serial statuses are `AVAILABLE`, `RESERVED`, `IN_TRANSIT`, `ISSUED`, `RETURNED` and `DAMAGED`. Issues can pick batches by first-expiry-first-out (FEFO), which skips expired and quarantined batches. An expiry alert list shows batches nearing expiry. Tracking is optional per product, and batch, serial and bin details are optional on receipts, issues, dispatches and transfer receipts. **Partly configured:** the goods receipt and goods issue dialogs in the app do not yet show batch, serial or bin fields, so these details can be sent only through the API today.

### 6.13 Zones and bins

The Zones & Bins page defines zones inside a warehouse and bins inside zones, and records how much of a product sits in each bin. Company Admins and the Super Admin create zones and bins. Super Admin, Company Admin and Warehouse Manager can assign stock to a bin or move it between bins. Bin quantities cannot go below zero. Bin allocation sits alongside the warehouse balance; the warehouse balance remains the authoritative stock figure.

### 6.14 Cycle counts, returns and reversals

**Cycle counts** compare a physical count with the system quantity. A count covers a full warehouse or selected products, can be blind (Warehouse Staff do not see the system quantity while counting), and never changes stock directly. Differences become stock adjustment requests with reason `CYCLE_COUNT`.

**Returns** send previously received goods back to a supplier (purchase return) or take previously issued goods back from a customer (sales return). Returns are created as drafts and change stock only when posted.

**Reversals** cancel a whole posted goods receipt or goods issue by writing compensating ledger lines. The original document is marked `REVERSED` and is never edited or deleted.

Section 10.8 gives the rules for all three.

### 6.15 Reports

The Reports module provides an overview report and reports for inventory (summary, current stock, low stock, movements, ledger), purchases (summary, orders, suppliers, products, receipts), sales (summary, orders, customers, products, goods issues), transfers (summary, orders, in transit, history) and stock valuation. Reports can be exported to Excel (XLSX). Every role can open reports; results are limited to the user's company and, for Warehouse Managers and Warehouse Staff, to their assigned warehouses.

Company Admins can record manual exchange rates and convert amounts between currencies. **Report schedules are Partly configured:** a Company Admin can create daily, weekly or monthly schedules and run them on demand, and each run records its status, file name and row count, but StockPilot does not store the generated file or deliver it to anyone, and automatic runs are not set up in the production deployment.

### 6.16 Users and administration

- **User Management** creates, edits and deactivates users and assigns warehouses. Super Admin, Company Admin and Warehouse Manager can use it, each within limits (section 8.3).
- **Invitations** send a single-use, time-limited link that lets a new user set a password. Company Admins and Warehouse Managers can invite the same roles they can create. The Super Admin can invite only Company Admins.
- **Companies** is available only to the Super Admin.
- **Settings** shows and edits company settings for Company Admins and the Super Admin, and shows a read-only summary of the platform's security protections.
- **Account Settings** lets every user change their sign-in email and password and see or revoke their active sessions.
- **Bulk Import** loads categories, products, suppliers and customers from CSV files, with a downloadable template, a preview that shows row errors, and a commit step. Company Admin and Super Admin only.

### 6.17 Notifications, audit logs and search

**Notifications** alert users about low stock and out-of-stock items, adjustment requests and cycle counts waiting for approval, purchase order, sales order and transfer status changes, dispatches and receipts. Users see an unread count and can mark one or all notifications as read.

**Audit logs** record who did what, when, to which record, in which company and warehouse, with before-and-after changes and the request ID. Passwords, tokens, cookies and other secrets are removed before an event is stored. On PostgreSQL, a database trigger blocks any update or deletion of audit events. Super Admin, Company Admin and Warehouse Manager can read audit logs within their scope. Warehouse Staff cannot.

**Global search** finds products, categories, customers and warehouses for every role, plus suppliers and purchase orders for every role except Warehouse Staff, plus users for the Super Admin and Company Admins.

**Document PDFs** are available for purchase orders, goods receipts, sales orders, goods issues, stock transfers, purchase returns and sales returns, limited to the user's company and assigned warehouses. Warehouse Staff cannot download purchase order PDFs.

### 6.18 How the modules relate

<!-- diagram: modules -->
```text
Master data: Products, Categories, Warehouses, Suppliers, Customers
   -> Purchasing -> Goods receipt  -> Inventory balance + Stock ledger -> Valuation -> Reports
   -> Sales      -> Goods issue    -> Inventory balance + Stock ledger -> Valuation -> Reports
   -> Transfers  -> Dispatch / Receipt -> Inventory balance + Stock ledger
Adjustments, Cycle counts, Returns, Reversals -> Inventory balance + Stock ledger
Every module -> Audit log, Notifications
```

The StockPilot module relationship diagram shows master data feeding the three document flows: purchasing, sales and transfers. Each flow changes stock only through a posting document (goods receipt, goods issue, transfer dispatch or transfer receipt). Adjustments, cycle counts, returns and reversals also post through the same inventory balance and stock ledger. Valuation follows every ledger movement, and reports read from all of them.

## 7. Multi-tenancy

### 7.1 Company-scoped data

StockPilot is a multi-tenant platform: one database holds the data of many companies. Every business table has a `company_id` column, including warehouses, products, categories, suppliers, customers, inventory balances, the stock ledger, orders, receipts, issues, transfers, returns, counts, valuation, notifications and audit events. Many tables use composite foreign keys, such as (company, warehouse) and (company, product), so the database itself rejects a record that points to a warehouse or product from a different company.

### 7.2 How the backend enforces tenant isolation

- **Company from the session, not the request.** For Company Admins, Warehouse Managers and Warehouse Staff, the backend takes the company from the signed-in user's record and filters every query by it. A company ID sent in a request cannot widen that scope.
- **Super Admin.** The Super Admin has no company. When listing, the Super Admin may filter by a company. When creating a record, the Super Admin must name an active company.
- **Warehouse scope.** For Warehouse Managers and Warehouse Staff, the backend also limits reads and writes to their assigned warehouses. Transfers check the source warehouse for dispatch and the destination warehouse for receipt.
- **Inactive companies.** Users of a deactivated company cannot sign in, existing sessions stop working, and no new records can be created for that company.
- **Not found, not forbidden.** In most modules, a record from another company is reported as not found, which avoids revealing that it exists. A few administrative endpoints, such as audit logs and invitations, refuse the request with a permission error instead.

### 7.3 Shared platform features versus tenant data

| Shared across the platform | Owned by one company |
| --- | --- |
| The application code, API and database schema | Warehouses, products, categories, suppliers, customers |
| Role definitions and permission rules | Users (except the Super Admin) and their warehouse assignments |
| Security settings such as session lifetime and sign-in protection | Company settings: currency, time zone, prefixes, default warehouse |
| The Super Admin account and company deletion audit records | Stock balances, ledger, orders, documents, valuation, notifications, audit events, report schedules and exchange rates |

The table shows that only the application itself, its rules, platform security settings and Super Admin records are shared. All operational data belongs to exactly one company.

## 8. Roles and permissions

### 8.1 How permissions are enforced

StockPilot checks permissions on the backend for every request. Each endpoint requires a signed-in session and, for changes, a valid CSRF token. Most endpoints then check the role against a fixed list. Some actions add a second check in the service layer, for example "you cannot approve your own request" or "you must be assigned to the source warehouse". Hiding a button in the interface is never the only protection.

### 8.2 Permission table

In the table, "Yes" means allowed, "No" means refused by the backend, and "Assigned" means allowed only in the user's assigned warehouses. Warehouse Managers and Warehouse Staff are always limited to their assigned warehouses, even where the cell says "Yes".

| Action | Super Admin | Company Admin | Warehouse Manager | Warehouse Staff |
| --- | --- | --- | --- | --- |
| Manage companies | Yes | No | No | No |
| View and edit company settings | Yes | Yes | No | No |
| Create and edit users | Yes, any role | Warehouse Manager and Warehouse Staff only | Warehouse Staff in own warehouses only | No |
| Send invitations | Company Admin only | Warehouse Manager and Warehouse Staff only | Warehouse Staff in own warehouses only | No |
| View warehouses, products and categories | Yes | Yes | Assigned warehouses; all products and categories | Assigned warehouse; all products and categories |
| Create and edit warehouses, products, categories | Yes | Yes | No | No |
| View suppliers and supplier catalogue | Yes | Yes | Yes | No |
| Create and edit suppliers and supplier catalogue | Yes | Yes | No | No |
| View customers | Yes | Yes | Yes | Yes |
| Create and edit customers | Yes | Yes | No | No |
| Bulk import (CSV) | Yes | Yes | No | No |
| View inventory, ledger, reports and valuation | Yes | Yes | Assigned | Assigned |
| Record opening stock | Yes | Yes | No | No |
| Post a direct stock adjustment or reverse one | Yes | Yes | Assigned | No |
| Set low stock thresholds | Yes | Yes | No | No |
| Submit a stock adjustment request | Yes | Yes | Assigned | Assigned |
| Approve or reject a stock adjustment request (not own) | Yes | Yes | Assigned | No |
| Create, edit and submit purchase orders | Yes | Yes | Assigned; edit own drafts only | No |
| Approve or cancel purchase orders | Yes | Yes | No | No |
| Post a goods receipt | Yes | Yes | Assigned | Assigned |
| Override over-receipt on a goods receipt | Yes | Yes | No | No |
| Create, edit and submit sales orders | Yes | Yes | Assigned; edit own drafts only | No |
| Approve or cancel sales orders | Yes | Yes | No | No |
| Post a goods issue | Yes | Yes | Assigned | Assigned |
| Create, edit and submit stock transfers | Yes | Yes | Assigned; edit own drafts only | No |
| Approve or cancel stock transfers | Yes | Yes | No | No |
| Dispatch or receive a stock transfer | Yes | Yes | Assigned source or destination | Assigned source or destination |
| Dispatch above the approved quantity | Yes | Yes | No | No |
| Create, post and cancel purchase and sales returns | Yes | Yes | Assigned | No |
| Reverse a goods receipt or goods issue | Yes | Yes | Assigned | No |
| Create, start, review and complete cycle counts | Yes | Yes | Assigned | No |
| Record cycle count quantities | Yes | Yes | Assigned | Assigned |
| Set an opening unit cost | Yes | Yes | No | No |
| Manage batches and serial numbers | Yes | Yes | Assigned | No |
| Create zones and bins | Yes | Yes | No | No |
| Assign or move stock between bins | Yes | Yes | Assigned | No |
| Manage report schedules and exchange rates | Yes | Yes | No | No |
| Download document PDFs | Yes | Yes | Assigned | Assigned, except purchase orders |
| Read audit logs | Yes | Own company | Assigned warehouses | No |

The permission table above is derived from the backend role lists and service checks, not from the interface. A pattern runs through it: Warehouse Managers create and submit documents, Company Admins approve them, and Warehouse Staff carry out the physical steps (receiving, issuing, dispatching, receiving transfers and counting).

### 8.3 Additional role rules

- A Warehouse Manager must be assigned to at least one warehouse. A Warehouse Staff user must be assigned to exactly one warehouse. Super Admin and Company Admin users have no warehouse assignments.
- A Company Admin cannot manage Super Admins or other Company Admins. A Warehouse Manager can manage only Warehouse Staff assigned to the manager's own warehouses.
- Nobody can approve their own stock adjustment request. The requester or an approver can cancel a pending request.
- During a blind cycle count, Warehouse Staff do not see the system quantity or the difference, and cannot overwrite another counter's entry.

## 9. Inventory concepts

### 9.1 Quantities kept for each product in each warehouse

StockPilot keeps one inventory balance row for each combination of company, warehouse and product. The row holds these quantities, each with four decimal places:

| Quantity | Meaning | How it changes |
| --- | --- | --- |
| On hand (`on_hand_qty`) | Units physically in the warehouse. | Goes up with opening stock, accepted goods receipts, transfer receipts, accepted sales returns and increase adjustments. Goes down with goods issues, transfer dispatches, purchase returns and decrease adjustments. |
| Reserved (`reserved_qty`) | Units set aside for approved sales orders. | Goes up when a sales order is approved. Goes down when goods are issued or the sales order is cancelled. |
| Available (`available_qty`) | Units free to sell, transfer or remove. | Always calculated by the database. |
| Incoming (`incoming_qty`) | Units ordered on approved purchase orders but not yet received. | Goes up when a purchase order is approved. Goes down when goods are received (accepted plus rejected) or the purchase order is cancelled. |
| Low stock threshold | The level at which StockPilot flags low stock. | Set by a Company Admin or the Super Admin. |

### 9.2 Formulas

- **Available = On hand − Reserved.** The database stores this as a computed column. Incoming stock is never counted as available.
- **In transit (per transfer line) = Dispatched − Received accepted − Received rejected**, never below zero. In-transit quantity is calculated from transfer lines; it is not a column on the inventory balance.
- **Stock status:** "out of stock" when on hand is zero or less; otherwise "low stock" when a threshold is set (greater than zero) and available is at or below it; otherwise "in stock".
- **Ledger check:** for every product in every warehouse, on hand must equal the sum of all ledger quantity changes. The reconciliation endpoint reports any pair where the two differ. Similar checks compare incoming with open purchase order lines and reserved with sales order lines.

### 9.3 Database guarantees

The database rejects any change that would make on hand, reserved or incoming negative, or make reserved larger than on hand. The negative stock policy is "BLOCK" for every company, so StockPilot never allows negative stock.

### 9.4 The stock ledger

The stock ledger is a permanent, append-only record of every stock change. Each ledger line stores the company, warehouse and product, the movement type, the signed quantity change, on hand and reserved before and after, the source document, a reason code where relevant, remarks, the transaction date and the user. Ledger lines are never edited; mistakes are corrected with new, compensating lines.

The ledger movement types are `OPENING_STOCK`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`, `PURCHASE_RECEIPT`, `TRANSFER_OUT`, `TRANSFER_IN`, `SALES_ISSUE`, `SALES_RETURN`, `PURCHASE_RETURN` and `ADJUSTMENT_REVERSAL`. In API responses and filters, three are shown under different names: `PURCHASE_RECEIPT` as `GOODS_RECEIPT`, `SALES_RETURN` as `RETURN_IN`, and `ADJUSTMENT_REVERSAL` as `REVERSAL`.

### 9.5 Valuation

Valuation is kept separately from quantity, in a cost balance for each product in each warehouse holding the average unit cost (six decimal places), the total value and the currency. Each valuation movement links to its stock ledger line. Section 10.7 gives the costing rules.

## 10. Business rules

This section lists the rules the backend enforces for each document flow. A rule that blocks an action returns an error and changes nothing. All stock-changing steps run in one database transaction with row locks, so a failure leaves stock unchanged.

### 10.1 Purchase approval

<!-- diagram: purchase -->
```text
DRAFT --submit--> SUBMITTED --approve--> APPROVED --receipt--> PARTIALLY_RECEIVED --receipt--> FULLY_RECEIVED
DRAFT, SUBMITTED, APPROVED, PARTIALLY_RECEIVED --cancel--> CANCELLED
Stock effect: approve adds incoming; receipt adds accepted to on hand and removes accepted + rejected from incoming.
```

The purchase order flow diagram shows the six purchase order statuses and the point at which each status change affects stock.

| Step | Who | Rule | Stock effect |
| --- | --- | --- | --- |
| Create and edit | Super Admin, Company Admin, Warehouse Manager | Supplier, warehouse and products must be active and in the same company. Only `DRAFT` orders can be edited. A Warehouse Manager can edit only drafts they created. | None |
| Submit | Same as create | Only from `DRAFT`, and the order must have at least one line. | None |
| Approve | Super Admin, Company Admin | Only from `SUBMITTED`. | Incoming increases by each line's ordered quantity. |
| Cancel | Super Admin, Company Admin | Not allowed from `FULLY_RECEIVED` or `CANCELLED`. | If the order was `APPROVED` or `PARTIALLY_RECEIVED`, the outstanding incoming quantity is released. |

### 10.2 Goods receipt

- A goods receipt can be posted only for a purchase order in `APPROVED` or `PARTIALLY_RECEIVED`.
- Each line has an accepted quantity and a rejected quantity. At least one must be greater than zero. A rejected quantity needs a rejection reason.
- Receiving more than the remaining ordered quantity is over-receipt. Over-receipt needs a Super Admin or Company Admin, an explicit override and a written reason.
- **Stock effect:** on hand increases by the accepted quantity only. Incoming decreases by accepted plus rejected, never below zero. A `PURCHASE_RECEIPT` ledger line is written for the accepted quantity.
- **Costing:** the accepted quantity enters the moving weighted average at the purchase order line's unit price.
- The purchase order becomes `FULLY_RECEIVED` when every line is complete, otherwise `PARTIALLY_RECEIVED`.

### 10.3 Sales approval

<!-- diagram: sales -->
```text
DRAFT --submit--> SUBMITTED --approve (reserve)--> APPROVED --goods issue--> PARTIALLY_FULFILLED --goods issue--> FULLY_FULFILLED
DRAFT, SUBMITTED, APPROVED, PARTIALLY_FULFILLED --cancel (release reservation)--> CANCELLED
Stock effect: approve reserves; goods issue lowers on hand and reserved.
```

The sales order flow diagram shows the six sales order statuses, where stock is reserved and where it leaves the warehouse.

| Step | Who | Rule | Stock effect |
| --- | --- | --- | --- |
| Create and edit | Super Admin, Company Admin, Warehouse Manager | Customer, warehouse and products must be active and in the same company. Only `DRAFT` orders can be edited. A Warehouse Manager can edit only drafts they created. | None |
| Submit | Same as create | Only from `DRAFT`, with at least one line. | None |
| Approve | Super Admin, Company Admin | Only from `SUBMITTED`. The backend compares each product's ordered quantity with available stock (on hand minus reserved; incoming is not counted). A shortage blocks approval unless the approver sets an override and gives a reason. | Reserved increases by the ordered quantity, or by the available quantity if that is smaller. |
| Cancel | Super Admin, Company Admin | Not allowed from `FULLY_FULFILLED` or `CANCELLED`. | Any remaining reservation is released. |

When a shortage override is used, the order is approved with only part of its quantity reserved. **Unverified:** no code was found that adds the missing reservation later when stock arrives.

### 10.4 Goods issue

- A goods issue can be posted only for a sales order in `APPROVED` or `PARTIALLY_FULFILLED`.
- The issued quantity must be greater than zero, cannot exceed the line's remaining quantity, and cannot exceed the quantity reserved for that line.
- **Stock effect:** on hand and reserved both decrease by the issued quantity. A `SALES_ISSUE` ledger line is written.
- **Costing:** cost of goods sold is recorded at the current average unit cost.
- The sales order becomes `FULLY_FULFILLED` when every line is complete, otherwise `PARTIALLY_FULFILLED`.

### 10.5 Stock transfers

<!-- diagram: transfer -->
```text
DRAFT --submit--> SUBMITTED --approve--> APPROVED --dispatch (stays APPROVED)--> receipt --> PARTIALLY_RECEIVED --receipt--> FULLY_RECEIVED
DRAFT, SUBMITTED, APPROVED (nothing dispatched) --cancel--> CANCELLED
Stock effect: dispatch lowers on hand at source (stock is in transit); receipt adds accepted to on hand at destination.
```

The stock transfer flow diagram shows the transfer statuses. Dispatch does not change the transfer status: it is recorded as a dispatch document and a history entry, and the dispatched quantity becomes in transit until it is received.

| Step | Who | Rule | Stock effect |
| --- | --- | --- | --- |
| Create and edit | Super Admin, Company Admin, Warehouse Manager | Source and destination must be different, active warehouses of the same company. Only `DRAFT` transfers can be edited; a Warehouse Manager can edit only drafts they created. | None |
| Submit | Same as create | Only from `DRAFT`. | None |
| Approve | Super Admin, Company Admin | Only from `SUBMITTED`. The approver may set an approved quantity per line; otherwise it equals the requested quantity. | None |
| Dispatch | All four roles; Warehouse Managers and Warehouse Staff must be assigned to the source warehouse | Only from `APPROVED` or `PARTIALLY_RECEIVED`. Quantity above the approved quantity needs a Super Admin or Company Admin override with a reason. The source must have enough available stock. | On hand at the source decreases; a `TRANSFER_OUT` ledger line is written. |
| Receive | All four roles; Warehouse Managers and Warehouse Staff must be assigned to the destination warehouse | Accepted plus rejected cannot exceed the in-transit quantity. A rejected quantity needs a reason. | On hand at the destination increases by the accepted quantity; a `TRANSFER_IN` ledger line is written. Rejected quantity is not added to stock anywhere. |
| Cancel | Super Admin, Company Admin | Not allowed from `FULLY_RECEIVED` or `CANCELLED`, and not allowed once any quantity has been dispatched. | None |

The transfer becomes `FULLY_RECEIVED` when every line's received quantity reaches its approved quantity and nothing is left in transit. **Costing:** the destination receives stock at the unit cost recorded when it left the source.

### 10.6 Adjustments

**Opening stock.** Only a Super Admin or Company Admin can record opening stock. It can be recorded once per product per warehouse, and only before any other stock movement exists for that pair. After that, use an adjustment.

**Direct stock adjustment.** Super Admin, Company Admin or Warehouse Manager can increase or decrease stock immediately with a reason code. A decrease cannot take on hand below zero or below the reserved quantity. A direct adjustment can be reversed once, if enough available stock remains.

**Stock adjustment request.** Statuses: `PENDING_APPROVAL`, `APPROVED`, `REJECTED`, `CANCELLED`.

- Any role can submit a request for a warehouse it can access. The request records the system on hand at the time of the request.
- Super Admin, Company Admin or Warehouse Manager can approve or reject it, but never their own request. A rejection needs a reason.
- At approval, the backend checks that on hand has not changed since the request. If it has, the request is stale and must be rejected or cancelled and submitted again.
- **Stock effect:** stock changes only on approval, which writes an `ADJUSTMENT_IN` or `ADJUSTMENT_OUT` ledger line and updates valuation.

**Reason codes** for adjustments are `CYCLE_COUNT`, `DAMAGED`, `EXPIRED`, `FOUND`, `THEFT_LOSS` and `DATA_CORRECTION`, plus `REVERSAL` for reversing a direct adjustment.

**Date limits.** Inventory postings cannot be dated in the future and cannot be backdated by more than 365 days. Discrete units of measure reject fractional quantities everywhere.

### 10.7 Costing

- **Method:** moving weighted average cost, per product per warehouse, calculated with exact decimal arithmetic to six decimal places.
- **Incoming formula:** new average = ((existing quantity × existing average) + (received quantity × unit cost)) ÷ new quantity. If there was no stock or no valuation before, the new average is the receipt's unit cost.
- **Outgoing rule:** issues, dispatches, purchase returns and decrease adjustments are valued at the current average. Past cost of goods sold is never recalculated after later receipts.
- **Sources of unit cost:** purchase order line unit price for goods receipts; the original issue cost for sales returns; the dispatch cost for transfer receipts; the current average for approved increase adjustments.
- **Unvalued stock:** stock without a known cost stays unvalued until a Super Admin or Company Admin sets an opening unit cost, which can be done once per product per warehouse.
- **Partly configured:** opening stock, direct stock adjustments and their reversals change quantity but do not post a valuation movement. Only adjustments that go through an approved stock adjustment request update valuation. The total value can therefore drift from quantity × average after direct adjustments.

### 10.8 Returns and reversals

**Purchase returns** (`DRAFT`, `POSTED`, `CANCELLED`) are created against a `POSTED` goods receipt. The total returned for a receipt line cannot exceed that line's accepted quantity. Posting needs enough on hand and cannot take on hand below reserved; it writes a `PURCHASE_RETURN` ledger line and lowers on hand. Only drafts can be posted or cancelled. Super Admin, Company Admin and Warehouse Manager can create, post and cancel returns.

**Sales returns** (`DRAFT`, `POSTED`, `CANCELLED`) are created against a `POSTED` goods issue. The total returned cannot exceed the issued quantity. Each line splits into accepted and rejected; only accepted quantity goes back into on hand, through a `SALES_RETURN` ledger line. A sales return never recreates a reservation.

**Reversals** apply to a whole goods receipt or goods issue and can be done once per document, by a Super Admin, Company Admin or Warehouse Manager, with a reason of at least three characters.

- Reversing a goods receipt removes the accepted quantity from on hand, cannot take on hand below zero or below reserved, puts the quantity back into incoming if the purchase order is not cancelled, and recalculates the purchase order status.
- Reversing a goods issue puts the quantity back into on hand and, if the sales order is not cancelled, back into reserved, and recalculates the sales order status.
- The original document's status becomes `REVERSED`. Compensating ledger lines point to the original lines. Valuation is reversed at the original cost.

**Cycle counts** (`DRAFT`, `IN_PROGRESS`, `PENDING_REVIEW`, `COMPLETED`, `CANCELLED`): starting a count captures the system on hand for each line; counting never changes stock; submitting for review needs every line counted; each difference becomes a stock adjustment request with reason `CYCLE_COUNT`; and the count can be completed only when every difference has an approved request.

## 11. Security and data integrity

### 11.1 Passwords

Passwords are hashed with Argon2id and never stored or logged in plain text. Hashes are upgraded automatically at sign-in when the hashing settings change. New passwords must have at least eight characters. Changing a password signs the user out of all sessions. There is no public sign-up: accounts are created by the initial seed, by authorised users in User Management, or by accepting an invitation.

### 11.2 Sessions and sign-in protection

- The session token is random, sent only in an HttpOnly cookie, and stored in the database only as a hash.
- In production, cookies are always marked Secure and use the SameSite=Lax policy.
- A standard session lasts a fixed time (12 hours by default) and a "remember me" session lasts longer (30 days by default). Activity does not extend a session.
- Users can list their active sessions and revoke one or all others.
- Repeated failed sign-ins for an account or from one network address trigger temporary blocking. The exact limits are deployment settings and are not published here.
- Password reset gives the same reply whether or not the account exists, uses a single-use, short-lived link stored only as a hash, has its own rate limits, and signs the user out everywhere when the password changes. Invitation links are also single-use, time-limited and stored only as hashes.

### 11.3 Role-based access control

Every endpoint checks the user's role on the backend (section 8). Warehouse-scoped roles are also checked against their assigned warehouses. Interface changes cannot bypass these checks.

### 11.4 Tenant isolation

Every query is filtered by the user's company, and composite foreign keys stop records from referencing another company's warehouses or products (section 7).

### 11.5 CSRF protection

Every request that changes data must send the session's CSRF token in the `X-CSRF-Token` header. The backend compares it with the session's token in constant time and refuses the request if they differ. The API accepts cross-site requests only from configured frontend origins.

### 11.6 Database constraints

Constraints in PostgreSQL enforce, among others: non-negative on hand, reserved and incoming; reserved never above on hand; positive ordered, issued, requested and dispatched quantities; tax percentages between 0 and 100; valid statuses for every document; different source and destination warehouses on transfers; unique document numbers per company; and unique idempotency keys.

### 11.7 Transactions and concurrency

Each posting runs in one database transaction. Balance rows are locked in a fixed order before they change, which prevents two users from spending the same stock and avoids deadlocks. If two requests collide, one succeeds and the other receives a conflict error and can retry. Idempotency keys stop a retried request from posting twice.

### 11.8 Audit

Important actions in every module write an audit event, in most cases inside the same transaction as the change: sign-ins and sign-in blocks, user and company changes, document creation, approval, posting, cancellation and reversal, adjustments, settings changes and more. Sensitive values are removed before storage, and on PostgreSQL audit events cannot be updated or deleted. When a company is deleted, a separate platform-level deletion record remains.

### 11.9 Web hosting protections

Firebase Hosting adds a Content Security Policy, blocks framing of the site, prevents content-type sniffing, limits referrer information and disables browser features StockPilot does not use, such as the camera and microphone. API responses are marked as not cacheable.

## 12. AI roadmap (PLANNED)

> **Status: PLANNED.** Nothing in this section exists in the StockPilot code today. There is no AI assistant, no retrieval system, no knowledge-base service and no MCP server in the application. This section records intent only.

### 12.1 RAG assistant (PLANNED)

A retrieval-augmented generation (RAG) assistant will answer questions about StockPilot by retrieving passages from the StockPilot knowledge base, starting with this document (SP-KB-01), and citing them. The retrieval system is planned to be built in Rust.

### 12.2 Shared knowledge base with tenant-aware access (PLANNED)

The knowledge base will hold shared product documentation, such as this document, that every company may read. Any company-specific content added later must follow the same tenant isolation rules as the rest of StockPilot: one company's content must never be retrieved for another company's users.

### 12.3 Rust MCP server (PLANNED)

The existing project decision reserves Rust, using the RMCP library, for a future Model Context Protocol (MCP) server. The MCP server is intended to give AI assistants controlled access to StockPilot capabilities. It is not intended to replace the FastAPI backend, authentication or business logic.

### 12.4 One assistant for both (PLANNED)

The plan is a single assistant that uses both the knowledge base (to explain how StockPilot works) and the MCP server (to look up live, permitted data). The assistant should respect the same roles, warehouse assignments and company boundaries as the user it acts for.

## 13. Deployment and environments

### 13.1 Local development

- **Backend:** Python virtual environment, dependencies from `backend/requirements.txt` and `backend/requirements-dev.txt`, `alembic upgrade head` to create the schema, an optional seed script for the first company and administrator, then `uvicorn app.main:app --reload --port 8000`.
- **Frontend:** `npm install` and `npm run dev` in `frontend/`, served on port 5173.
- **Local services:** `docker-compose.yml` starts PostgreSQL and Mailpit, reachable only from the developer's machine. Mailpit captures emails so no real email is sent.
- **Configuration:** settings come from environment variables or a local `.env` file that is not committed. Template files (`.env.example`) list the variable names without real values.
- **Tests:** `pytest` in `backend/` (uses SQLite; PostgreSQL-specific tests are skipped unless a PostgreSQL database is configured) and `npm test` in `frontend/`.

### 13.2 Production

- **Backend:** a container on Google Cloud Run, built from `backend/Dockerfile` on Python 3.13, running as a non-root user. The database connection string comes from a secret store, not from the code or the workflow file.
- **Frontend:** a static build on Firebase Hosting. In production the frontend calls the API on the same site, and Firebase Hosting forwards `/api/**` to Cloud Run.
- **Database:** PostgreSQL on Neon.
- **Production settings:** production mode turns off interactive API documentation, forces Secure cookies and uses the cookie name that Firebase Hosting forwards.
- **Unverified:** the deployment workflow does not run database migrations. How and when migrations are applied to the production database could not be confirmed from the code.

### 13.3 CI/CD

Two GitHub Actions workflows run on pushes to `main`:

| Workflow | Runs when | Steps |
| --- | --- | --- |
| Deploy Backend (Cloud Run) | Files under `backend/` or the workflow change | Run the backend test suite on SQLite; if it passes, build the container image, push it to Google Artifact Registry and deploy a new Cloud Run revision. |
| Deploy Frontend (Firebase Hosting) | Files under `frontend/`, Firebase configuration or the workflow change | Run the frontend tests and production build; if they pass, deploy the build to Firebase Hosting. |

The CI/CD table shows that the backend and frontend deploy independently. Both workflows sign in to Google Cloud with short-lived workload identity federation credentials rather than stored keys, pin each third-party action to a fixed version, and can also be started by hand. Merging to `main` deploys to production.

## 14. Limitations and deferred features

### 14.1 Platform features

| Feature | Status | Detail |
| --- | --- | --- |
| Multi-factor authentication (MFA) | Deferred | No MFA exists in the backend or frontend. |
| Single sign-on (SSO) | Deferred | No SSO or external identity provider exists. Sign-in is email and password only. |
| Email delivery | Partly configured | Invitation and password reset emails are built and sent over SMTP when SMTP is turned on. SMTP is off by default and the production deployment workflow does not configure it, so production emails are not sent unless it is configured separately (Unverified). |
| Production image storage | Partly configured | Product images are checked (PNG, JPEG or WebP, up to 5 MB, verified by file content) and saved to a folder on the server's local disk. Cloud Run's local disk is not permanent and the deployment sets up no persistent storage, so uploaded images can be lost when the service restarts or scales. |
| Scheduled reports | Partly configured | Schedules can be created and run on demand, but generated files are not stored or delivered, and automatic runs are not configured in the production deployment. |
| FIFO costing | Deferred | Only moving weighted average costing exists. |
| Valuation of direct adjustments | Partly configured | Opening stock, direct adjustments and their reversals do not post valuation movements (section 10.7). |
| Batch, serial and bin entry on receipts and issues | Partly configured | Supported by the API, missing from the goods receipt and goods issue dialogs. |
| Reservation top-up after a shortage override | Unverified | No code was found that reserves the missing quantity later. |
| Product variants, picking and packing, warehouse capacity | Deferred | Mentioned in sidebar descriptions but not present in the code. |
| Browser and device coverage | Unverified | The interface was checked in Chrome on a Mac. Safari, mobile browsers, Windows and screen readers were not checked. |

### 14.2 Known interface bugs

The UI redesign review (`docs/redesign/final-review.md`) listed bugs that also exist on `main`. The following were confirmed again in the current code:

- The Audit Logs date filters do nothing: the page sends `start_date` and `end_date`, but the API expects `date_from` and `date_to`.
- Post and Cancel on a return act immediately without a confirmation step, and cancelling always records the fixed reason "Cancelled by user".
- The goods receipt and goods issue dialogs have no batch, serial or bin fields, although the API accepts them.
- Status badges on goods receipts and goods issues are always green, even when the document is `REVERSED`.
- The CSRF badge in Settings is always green, even if it said "Disabled". (The backend always enforces CSRF.)
- The Settings page still says perpetual costing (FIFO / Weighted Average) is not yet available. In fact moving weighted average costing is implemented, and FIFO is not.
- Empty lists tell read-only users to click an Add button they do not have, for example on the Categories, Products, Suppliers and Warehouses pages.
- The reversal detail view shows raw data, including internal IDs.
- There is no print button and no print layout.

The review also reported these issues, which were not re-checked line by line for this document: lists that show both an error and "No records found" when loading fails; a technical validation message on a malformed reset or invitation link; about 20 filter fields without labels; and dialogs that do not move, hold or return keyboard focus.

## 15. Glossary

| Term | Meaning in StockPilot |
| --- | --- |
| Available | On hand minus reserved. The quantity free to sell, transfer or remove. |
| Blind count | A cycle count in which Warehouse Staff do not see the system quantity while counting. |
| Company (tenant) | A business using StockPilot. Owns its own data, which other companies cannot see. |
| CSRF token | A per-session value the browser must send with every change request, to block forged requests from other sites. |
| Cycle count | A physical count of stock compared with the system quantity. |
| FEFO | First expiry, first out: issuing the batch that expires soonest first. |
| Goods issue (GI) | The document that records stock leaving a warehouse against a sales order. |
| Goods receipt (GRN) | The document that records stock arriving against a purchase order. |
| Idempotency key | A value sent with a posting request so that a retried request does not post twice. |
| Incoming | Quantity on approved purchase orders that has not been received yet. |
| In transit | Quantity dispatched on a stock transfer that has not been received yet. |
| Moving weighted average cost (WAC) | A unit cost recalculated on every receipt as the quantity-weighted average of existing and received stock. |
| On hand | Quantity physically in a warehouse. |
| Opening cost | A one-time unit cost set for stock that has no recorded cost. |
| Opening stock | The first recorded quantity of a product in a warehouse. |
| Override | A recorded decision by an authorised user, with a reason, to go past a normal limit such as over-receipt or a stock shortage. |
| Reserved | Quantity set aside for approved sales orders. |
| Reversal | A full cancellation of a posted goods receipt or goods issue using compensating ledger lines. |
| Stock adjustment request | A request to change stock that another authorised user must approve. |
| Stock ledger | The permanent, append-only record of every stock change. |
| Super Admin | The platform-level role that manages all companies. |
| Warehouse scope | The set of warehouses a Warehouse Manager or Warehouse Staff user is assigned to. |

## 16. Related documents

This document is the first of fifteen planned StockPilot knowledge base documents. The other fourteen are **PLANNED** and do not exist yet.

| Document ID | Title | Status |
| --- | --- | --- |
| SP-KB-02 to SP-KB-15 | Titles to be confirmed | PLANNED |

## 17. Version history

| Version | Date | Author | Changes |
| --- | --- | --- | --- |
| 1.0 | 24 December 2026 | StockPilot AI | First published version, written from the application code. |
