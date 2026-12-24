# 04 — StockPilot Procurement, Sales & Order Management

## Document information

| Field | Value |
| --- | --- |
| Document ID | SP-KB-04 |
| Title | StockPilot Procurement, Sales & Order Management |
| Version | 1.0 |
| Scope | GLOBAL |
| Date | 24 December 2026 |
| Status | Published |
| Format | PDF and Markdown |
| Audience | Procurement teams, sales teams, warehouse leads, Company Admins, Super Admins, QA engineers and StockPilot AI Assistant |
| Companion documents | SP-KB-01 (System Overview), SP-KB-02 (Inventory Operations & Business Rules), SP-KB-03 (Administration, Master Data & Access Control) |
| Source of truth | StockPilot SQLAlchemy models, Pydantic schemas, FastAPI routes, service layer and Alembic migrations `0001`–`0030` |

This document focuses strictly on commercial order transactions: **Purchase Orders, Goods Receipts, Sales Orders, Goods Issues, Purchase Returns, Sales Returns, overrides, idempotency and reversals**. For stock-balance mechanics and WAC math, refer to **SP-KB-02**. For user roles, login security and master data governance, refer to **SP-KB-03**.

Status labels:

- **Implemented**: enforced in current backend code and database constraints.
- **Limitation**: confirmed functional boundary in the current release.
- **Deferred / Planned**: not implemented in the current release.

---

## Chapter 1 — Commercial operations overview

StockPilot separates commercial commitments (orders) from physical stock execution (receipts, issues and returns):

| Side | Commitment Document | Physical Execution Document | Return Document | Reversal Support |
| --- | --- | --- | --- | --- |
| **Inbound (Procurement)** | `purchase_orders` (`PO`) | `goods_receipts` (`GRN`) | `purchase_returns` | `GOODS_RECEIPT` via `document_reversals` |
| **Outbound (Sales)** | `sales_orders` (`SO`) | `goods_issues` (`GI`) | `sales_returns` | `GOODS_ISSUE` via `document_reversals` |

Every order and execution document is scoped to one `(company_id, warehouse_id)`. Commercial documents also store `currency_code` (inheriting `company_settings.base_currency` when omitted), full line-level tax/discount snapshots, and user/timestamp tracking (`created_by_id`, `submitted_by_id`, `approved_by_id`, `cancelled_by_id`).

---

## Chapter 2 — Purchase order management

### 2.1 Header and line structure

**`purchase_orders` header fields:** `po_number` (generated atomically from `purchase_order_prefix` + company sequence), `supplier_id`, `warehouse_id`, `po_date`, `expected_delivery_date`, `currency_code`, `status`, `notes`, `terms`, `cancel_reason`, `subtotal_amount`, `discount_amount`, `tax_amount`, `grand_total`.

**`purchase_order_lines` fields:** `line_number`, `product_id`, `uom`, `ordered_qty`, `unit_price`, `discount_type` (`NONE`, `PERCENT`, `AMOUNT`), `discount_value`, `discount_amount`, `tax_percent`, `line_subtotal`, `tax_amount`, `line_total`, `received_accepted_qty`, `received_rejected_qty`, `notes`.

### 2.2 Creation, editing and cancellation rules

- Only active suppliers, active warehouses and active products belonging to the **same company** are allowed.
- Each PO requires one or more valid lines with positive `ordered_qty` and non-negative pricing.
- `DRAFT` orders can be edited before submission/approval.
- Orders in `DRAFT`, `SUBMITTED` or `APPROVED` (before receipt completion) can be cancelled with a `cancel_reason`; cancelling an approved order releases its open `incoming_qty`.
- Duplicate PO numbers are prevented by company-scoped atomic sequences (`purchase_order_sequences`).

---

## Chapter 3 — Purchase order lifecycle

### 3.1 Status transitions (`PO_STATUSES`)

```
DRAFT ──→ SUBMITTED ──→ APPROVED ──→ PARTIALLY_RECEIVED ──→ FULLY_RECEIVED
  │           │             │
  └───────────┴─────────────┴──→ CANCELLED
```

| Status | Meaning | `incoming_qty` Impact |
| --- | --- | --- |
| `DRAFT` | Editable order prepared by buyer/manager | None |
| `SUBMITTED` | Sent for approval | None |
| `APPROVED` | Approved commitment ready for receiving | Increases by line `ordered_qty` |
| `PARTIALLY_RECEIVED` | One or more GRNs posted; open balance remains | Reduced by posted receipt qty |
| `FULLY_RECEIVED` | All ordered quantities satisfied | Open `incoming_qty` cleared to `0` |
| `CANCELLED` | Terminated before completion (`cancel_reason` recorded) | Open `incoming_qty` released |

### 3.2 Approval and permissions

- **Create / submit:** `warehouse_manager`, `company_admin`, `superadmin` (`PO_CREATE_SUBMIT_ROLES`).
- **Approve / admin / cancel:** `company_admin`, `superadmin` (`PO_ADMIN_ROLES`).
- **Receive (GRN):** `warehouse_staff`, `warehouse_manager`, `company_admin`, `superadmin` (`PO_RECEIVE_ROLES`).
- **Invalid transitions:** Receiving against `DRAFT`, `SUBMITTED`, `FULLY_RECEIVED` or `CANCELLED` POs is rejected.

---

## Chapter 4 — Goods receipt and purchase completion

### 4.1 GRN fields and idempotency

**`goods_receipts`:** `purchase_order_id`, `warehouse_id`, `receipt_number`, `receipt_date`, `status` (`POSTED`, `REVERSED`), `notes`, `received_by_id`, `idempotency_key`, `request_fingerprint`, `over_receive_override`, `over_receive_reason`, `override_by_id`, `override_at`.

**`goods_receipt_lines`:** `purchase_order_line_id`, `product_id`, `accepted_qty`, `rejected_qty`, `rejection_reason`, `remarks`, `ledger_entry_id`, plus nullable traceability fields (`batch_number`, `manufacturing_date`, `expiry_date`, `serial_numbers_json`, `bin_id`).

### 4.2 Partial receipts, rejections and over-receive override

- Multiple GRNs can be posted against a single PO until all lines are complete.
- `accepted_qty` increases `on_hand_qty` and recalculates warehouse Moving WAC (see **SP-KB-02**); `rejected_qty` is logged with `rejection_reason` and excluded from sellable stock.
- **Over-receive guard (Implemented):** Receipt exceeding remaining open ordered quantity is rejected unless an authorized **over-receive override** is explicitly supplied with `over_receive_override = true` and `over_receive_reason` (audited via `override_by_id` and `override_at`).
- **Idempotency:** Retrying a GRN with the same `idempotency_key` and `request_fingerprint` returns the original result instead of double-receiving stock. Reusing the key with a different payload is rejected as a conflict.

---

## Chapter 5 — Sales order management

### 5.1 Header and line structure

**`sales_orders` header fields:** `so_number` (generated atomically from `sales_order_prefix` + company sequence), `customer_id`, `warehouse_id`, `order_date`, `requested_delivery_date`, `currency_code`, `customer_reference`, `status`, `notes`, `delivery_instructions`, `cancel_reason`, `subtotal_amount`, `discount_amount`, `tax_amount`, `grand_total`, `insufficient_stock_override`, `override_reason`, `override_by_id`, `override_at`, `approval_idempotency_key`, `approval_fingerprint`.

**`sales_order_lines` fields:** `line_number`, `product_id`, `uom`, `ordered_qty`, `reserved_qty`, `fulfilled_qty`, `unit_price`, `discount_type` (`NONE`, `PERCENT`, `AMOUNT`), `discount_value`, `discount_amount`, `tax_percent`, `line_subtotal`, `tax_amount`, `line_total`, `notes`.

### 5.2 Creation, validation and cancellation

- Customer, warehouse and products must be active and belong to the same `company_id`.
- `DRAFT` orders can be edited without affecting inventory balances.
- Duplicate SO numbers are prevented by company-scoped atomic sequences (`sales_order_sequences`).
- Cancelling an `APPROVED` sales order releases unissued `reserved_qty` back to `available_qty`.

---

## Chapter 6 — Sales order lifecycle

### 6.1 Status transitions (`SO_STATUSES`)

```
DRAFT ──→ SUBMITTED ──→ APPROVED ──→ PARTIALLY_FULFILLED ──→ FULLY_FULFILLED
  │           │             │
  └───────────┴─────────────┴──→ CANCELLED
```

### 6.2 Approval, reservation and insufficient-stock handling

- Approving a sales order reserves stock per line (`reserved_qty`) inside an atomic transaction using `approval_idempotency_key` and `approval_fingerprint`.
- When available stock covers the line, the full `ordered_qty` is reserved (`available_qty = on_hand_qty - reserved_qty`).
- When available stock is insufficient, approval is blocked unless an authorized admin explicitly supplies `insufficient_stock_override = true` with `override_reason` (reserving available stock only — never violating `reserved_qty <= on_hand_qty`).
- Override metadata (`override_by_id`, `override_at`, `override_reason`) is permanently stored on the sales order and recorded in `audit_events`.
- Low-stock / out-of-stock notifications are emitted inside the same transaction when stock crosses thresholds.

---

## Chapter 7 — Goods issue and sales completion

### 7.1 GI fields and dispatch workflow

**`goods_issues`:** `sales_order_id`, `warehouse_id`, `issue_number`, `issue_date`, `status` (`POSTED`, `REVERSED`), `notes`, `issued_by_id`, `idempotency_key`, `request_fingerprint`, `posted_at`.

**`goods_issue_lines`:** `sales_order_line_id`, `product_id`, `issued_qty`, `remarks`, `ledger_entry_id`, plus optional traceability fields (`batch_number`, `serial_numbers_json`, `bin_id`).

### 7.2 Partial fulfilment, completion and reversals

- Multiple goods issues can be posted against an approved SO (`PARTIALLY_FULFILLED` → `FULLY_FULFILLED`).
- Each GI deducts `on_hand_qty` and releases corresponding `reserved_qty`, writes `SALES_ISSUE` to `stock_ledger`, records COGS at carrying WAC, and enforces FEFO/serial rules for tracked products (see **SP-KB-02**).
- Reusing `idempotency_key` with matching `request_fingerprint` prevents double dispatch.
- Reversing a posted GI via `document_reversals` marks it `REVERSED`, restores stock balance, writes compensating ledger entries and posts compensating valuation movements.

---

## Chapter 8 — Purchase returns

### 8.1 Structure and validation

- **`purchase_returns`:** `warehouse_id`, `supplier_id`, `purchase_order_id`, `goods_receipt_id`, `return_number`, `status` (`DRAFT`, `POSTED`, `CANCELLED`), `reason`, `notes`, `created_by_id`, `posted_by_id`, `posted_at`, `cancelled_at`, `cancel_reason`.
- **`purchase_return_lines`:** `goods_receipt_line_id`, `product_id`, `quantity`, `unit_price_snapshot`, `ledger_entry_id`, `batch_number`, `serial_numbers_json`, `bin_id`.

### 8.2 Operational behaviour and limitations

- Every line must link directly to a posted `goods_receipt_line_id` and cannot return more than the remaining returnable quantity.
- Posting deducts `on_hand_qty` (blocked if it would go negative), writes `PURCHASE_RETURN` to `stock_ledger`, reverses inventory value via `apply_outgoing_cost()`, and deducts batch/serial/bin allocations.
- **Limitation:** Supplier credit notes, accounts payable adjustments and refund tracking are **not implemented** (deferred).

---

## Chapter 9 — Sales returns

### 9.1 Structure and disposition handling

- **`sales_returns`:** `warehouse_id`, `customer_id`, `sales_order_id`, `goods_issue_id`, `return_number`, `status` (`DRAFT`, `POSTED`, `CANCELLED`), `reason`, `notes`, `created_by_id`, `posted_by_id`, `posted_at`, `cancelled_at`, `cancel_reason`.
- **`sales_return_lines`:** `goods_issue_line_id`, `product_id`, `accepted_qty`, `rejected_qty`, `unit_price_snapshot`, `ledger_entry_id`, `batch_number`, `serial_numbers_json`, `damaged_serial_numbers_json`, `bin_id`.

### 9.2 Restocking and non-restocking rules

- **`accepted_qty` (sellable):** Restored to `on_hand_qty`, recorded as `SALES_RETURN` in `stock_ledger`, and valued via `apply_incoming_cost()`.
- **`rejected_qty` / `damaged_serial_numbers_json`:** Logged for traceability; damaged serials are marked **`DAMAGED`** rather than `AVAILABLE`, preventing accidental resale.
- **Limitation:** Customer refunds, credit notes and invoice reversal accounting are **not implemented** (deferred).

---

## Chapter 10 — Approvals and permissions

| Action | `superadmin` | `company_admin` | `warehouse_manager` | `warehouse_staff` |
| --- | :---: | :---: | :---: | :---: |
| Create / edit / submit PO | Yes | Yes | Yes | No |
| Approve / cancel PO | Yes | Yes | No | No |
| Post GRN (receive goods) | Yes | Yes | Yes (assigned) | Yes (assigned) |
| Create / edit / submit SO | Yes | Yes | Yes | No |
| Approve / cancel SO | Yes | Yes | No | No |
| Post GI (issue goods) | Yes | Yes | Yes (assigned) | Yes (assigned) |
| Reverse GRN / GI | Yes | Yes | Limited (see API) | No |
| View PO / SO history | All | Own co. | Assigned | Assigned |

Operational roles are strictly restricted to their own `company_id`, and Warehouse Managers/Staff are restricted to their assigned warehouses. All checks run on FastAPI dependencies regardless of UI visibility.

---

## Chapter 11 — Transaction integrity

- **Atomic transactions:** Order approval, GRN posting, GI posting, return posting and reversals each commit balance updates, ledger entries, valuation movements, tracking allocations, notifications and audit events in a **single database transaction**. Any failure rolls back all changes together.
- **Idempotency:** GRNs (`goods_receipts.idempotency_key`), GIs (`goods_issues.idempotency_key`), SO approvals (`sales_orders.approval_idempotency_key`), stock ledger entries and valuation movements store idempotency keys + payload fingerprints to prevent duplicate execution on retries.
- **Concurrency:** On PostgreSQL, balance and cost rows are locked via `SELECT ... FOR UPDATE`.
- **Reversal over deletion:** Posted GRNs and GIs are never deleted; `document_reversals` preserves `original_document_id`, `original_document_number`, `reversal_number`, `parent_order_id`, `reason`, `reversed_by_id`, `reversed_at` and `line_summary_json`.
- **Immutable history:** `trg_stock_ledger_immutable` and `trg_audit_events_immutable` enforce append-only records at the PostgreSQL layer.

---

## Chapter 12 — Practical commercial scenarios

| # | Scenario | Key Steps & Enforced Behaviour |
| --- | --- | --- |
| 1 | **Standard PO → GRN** | Manager creates `DRAFT` PO (`100`) → Admin approves (`incoming_qty = +100`) → Staff posts GRN (`100` accepted) → `on_hand +100`, `incoming 0`, PO `FULLY_RECEIVED`. |
| 2 | **Partial Purchase Receipt** | PO for `100` approved → GRN-1 accepts `60` (`PARTIALLY_RECEIVED`, `incoming = 40`) → GRN-2 accepts `40` (`FULLY_RECEIVED`, `incoming = 0`). |
| 3 | **Rejected Goods on Receipt** | GRN records `80` accepted + `5` rejected with `rejection_reason` → only `80` enters sellable `on_hand_qty` and WAC. |
| 4 | **Standard SO → GI** | Manager creates `DRAFT` SO (`30`) → Admin approves (`reserved +30`, `available -30`) → Staff posts GI (`30`) → `on_hand -30`, `reserved -30`, COGS recorded, SO `FULLY_FULFILLED`. |
| 5 | **Insufficient Stock at Approval** | SO requests `60`, only `40` available → approval blocked unless admin sets `insufficient_stock_override = true` with `override_reason` (reserves `40` max; never violates `reserved <= on_hand`). |
| 6 | **Partial Dispatch** | SO for `50` approved → GI-1 issues `20` (`PARTIALLY_FULFILLED`, `reserved = 30`) → GI-2 issues `30` (`FULLY_FULFILLED`, `reserved = 0`). |
| 7 | **Purchase Return** | Return linked to `goods_receipt_line_id` deducts `on_hand_qty`, logs `PURCHASE_RETURN`, reverses value via `apply_outgoing_cost()`. Credit note accounting is deferred. |
| 8 | **Customer Sales Return** | Return linked to `goods_issue_line_id` accepts `8` sellable + `2` damaged serials → `8` restored to `on_hand_qty`, `2` serials marked `DAMAGED` (blocked from resale). |
| 9 | **Cancelled Order** | Approved PO/SO cancelled with `cancel_reason` → releases open `incoming_qty` (PO) or `reserved_qty` (SO) without deleting the record. |
| 10 | **Reversed GRN / GI** | Posted GRN/GI reversed via `document_reversals` → status becomes `REVERSED`, compensating ledger and valuation rows written, original history preserved. |

---

## Version history

| Version | Date | Author | Notes |
| --- | --- | --- | --- |
| 1.0 | 24 December 2026 | StockPilot AI | Initial publication verified against StockPilot codebase (`0001`–`0030`). |
