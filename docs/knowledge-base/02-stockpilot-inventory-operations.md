# 02 — StockPilot Inventory Operations & Business Rules

## Document information

| Field | Value |
| --- | --- |
| Document ID | SP-KB-02 |
| Title | StockPilot Inventory Operations & Business Rules |
| Version | 1.0 |
| Scope | GLOBAL |
| Date | 24 December 2026 |
| Status | Published |
| Format | PDF and Markdown |
| Audience | Warehouse teams, Company Admins, Super Admins, QA engineers, developers and StockPilot AI Assistant |
| Companion document | SP-KB-01 — StockPilot System Overview (v1.0) |
| Source of truth | StockPilot application code (SQLAlchemy models, FastAPI routes, service layer and Alembic migrations `0001`–`0030`) |

This document complements **SP-KB-01 (StockPilot System Overview)** by detailing the exact operational workflows, state transitions, quantity calculations, validation rules, costing formulas and edge cases enforced by StockPilot. It does not repeat the platform architecture content covered in SP-KB-01.

Status labels used throughout this document:

- **Implemented**: behaviour exists in application code and is enforced by backend services and/or database constraints.
- **Limitation**: current functional boundary or constraint confirmed in the implementation.
- **Deferred / Planned**: capability not yet implemented in the current release.

---

## Chapter 1 — Inventory fundamentals

### 1.1 Product catalogue, categories and units

Products belong strictly to one company (`company_id`). Each product record tracks:

- Unique `sku` within the company (normalized to uppercase).
- `name`, optional `description`, optional `barcode`, and active flag (`is_active`).
- `category_id` referencing an active category in the same company. Categories support parent–child nesting (`categories.parent_id`, implemented in migration `0027`) with circular-parent prevention.
- `unit_of_measure` (e.g., `Piece (pcs)`, `Box`, `kg`), selected from grouped units in the UI.
- Optional traceability flags: `track_batches`, `track_serials`, and `track_expiry` (default `false`).
- Optional product image metadata (`image_storage_key`, `image_content_type`, `image_size_bytes`, `image_updated_at`). **Limitation**: Production image uploads return HTTP `503` until persistent object storage (GCS) is configured.

### 1.2 Company and warehouse relationships

Every operational inventory record carries both `company_id` and `warehouse_id`. Company-level settings (`company_settings`) define:

| Setting | Default | Enforcement |
| --- | --- | --- |
| `base_currency` | `INR` | 3-letter currency inherited by POs, SOs and cost balances when omitted |
| `timezone` | `UTC` | Used for scheduled reports |
| `fiscal_year_start_month` | `4` | Check constraint `1..12` |
| `default_warehouse_id` | `NULL` | Composite FK enforcing same `company_id` |
| `negative_stock_policy` | `BLOCK` | Database check constraint allows `'BLOCK'` only |
| `purchase_order_prefix` | `PO` | Up to 10 characters; sequence counter preserved on prefix change |
| `sales_order_prefix` | `SO` | Up to 10 characters; sequence counter preserved on prefix change |
| `stock_transfer_prefix` | `TR` | Up to 10 characters; sequence counter preserved on prefix change |

Inactive warehouses cannot receive new stock movements or new user assignments. Warehouse Managers and Warehouse Staff can only access warehouses explicitly assigned to them.

### 1.3 Inventory quantities and their meanings

StockPilot maintains one `inventory_balances` row per `(company_id, warehouse_id, product_id)` with quantities stored as `Decimal` at **4 decimal places (`0.0001`)**:

| Quantity | Storage | Formula / Meaning |
| --- | --- | --- |
| `on_hand_qty` | Stored column | Physical units currently inside the warehouse (`>= 0`). |
| `reserved_qty` | Stored column | Units committed to approved sales orders and not yet issued (`>= 0`, `<= on_hand_qty`). |
| `available_qty` | Persisted computed column | `on_hand_qty - reserved_qty`. Excludes `incoming_qty` until goods are received. |
| `incoming_qty` | Stored column | Units on approved purchase orders not yet received (`>= 0`). |
| `low_stock_threshold` | Stored column | Optional reorder trigger used for low-stock alerts and notifications. |
| `in_transit_qty` | **Derived** (not stored on `inventory_balances`) | Calculated per `StockTransferLine` from dispatched quantity minus received/rejected quantity. Exposed via the in-transit listing API. |

Database check constraints on `inventory_balances` enforce:

- `on_hand_qty >= 0`
- `reserved_qty >= 0`
- `incoming_qty >= 0`
- `reserved_qty <= on_hand_qty`

---

## Chapter 2 — Supplier and purchasing workflow

### 2.1 Supplier management

Suppliers are scoped to a single company (`company_id`). Each supplier has a unique `code` (uppercase), required `name`, and optional contact details (`contact_person`, `email`, `phone`, `alternate_phone`, `address`, `city`, `state`, `postal_code`, `country`, `tax_id`, `website`, `notes`) plus `is_active`. Suppliers are deactivated rather than hard-deleted so purchasing history remains intact.

The **Supplier-Product Catalogue** (`supplier_products`) links suppliers and products with supplier-specific SKUs, purchase prices, MOQ, lead times, and a preferred-supplier flag enforced by a unique constraint (`uq_supplier_products_preferred_per_product`).

CSV bulk import (`POST /api/v1/imports/suppliers/commit`) validates required fields (`code`, `name`), email format, duplicate codes within the CSV file, and existing codes in the company, creating valid rows with `is_active = true` and returning partial-success reports.

### 2.2 Purchase order lifecycle

Purchase order statuses (`PO_STATUSES`):

```
DRAFT → SUBMITTED → APPROVED → PARTIALLY_RECEIVED → FULLY_RECEIVED
  │         │           │
  └─────────┴───────────┴──→ CANCELLED
```

Line discounts support `PO_DISCOUNT_TYPES`: `NONE`, `PERCENT`, and `AMOUNT`.

### 2.3 Purchase order creation, approval and incoming stock

- A Warehouse Manager, Company Admin or Super Admin creates a `DRAFT` purchase order with one or more product lines referencing an active supplier and active warehouse.
- Unit prices, quantities (`> 0`), discounts and tax rates calculate line totals, `subtotal_amount`, `tax_amount` and `grand_total`.
- If currency is omitted, the order inherits `company_settings.base_currency`.
- Approving a purchase order increases `inventory_balances.incoming_qty` for each line's ordered quantity in the destination warehouse.
- Cancelling an order before receipt releases any open `incoming_qty` associated with it.

### 2.4 Validation and failure cases

- Inactive suppliers, warehouses or products are rejected.
- Cross-company entity IDs are rejected (company isolation enforced on every service query).
- Invalid status transitions (for example, receiving against a `DRAFT` or `CANCELLED` PO) are rejected with HTTP `400` or `409`.
- Purchase order numbers are generated atomically using company-scoped sequence counters and `purchase_order_prefix` so concurrent creation cannot emit duplicate numbers.

---

## Chapter 3 — Goods receipt

### 3.1 Goods receipt workflow

Goods receipts (`goods_receipts`, statuses: `POSTED`, `REVERSED`) record physical arrival of stock against an `APPROVED` or `PARTIALLY_RECEIVED` purchase order.

Each goods receipt line references the source `purchase_order_line_id` and records:

- `received_qty` / `accepted_qty` (stock added to warehouse `on_hand_qty`).
- `rejected_qty` (damaged or non-conforming units **not** added to sellable `on_hand_qty`).
- Optional tracking fields (migration `0028`): `batch_number`, `manufacturing_date`, `expiry_date`, `serial_numbers_json`, and destination `bin_id` for batch/serial/bin-tracked products.

### 3.2 Partial receipts and PO status updates

- Receiving less than the total ordered quantity transitions the PO to `PARTIALLY_RECEIVED`.
- Receiving the remaining open quantity transitions the PO to `FULLY_RECEIVED`.
- Attempting to receive more than the remaining open quantity on any PO line is rejected.

### 3.3 Stock ledger and inventory updates

When a goods receipt posts inside a single database transaction:

1. `inventory_balances.on_hand_qty` increases by the accepted quantity.
2. `inventory_balances.incoming_qty` decreases by the received quantity applied against the PO line.
3. `available_qty` increases automatically (`on_hand_qty - reserved_qty`).
4. A permanent `stock_ledger` entry is written with `movement_type = 'PURCHASE_RECEIPT'`.
5. `valuation_service.apply_incoming_cost()` updates the Moving Weighted Average Cost using the line's net unit cost.
6. Batch, serial and bin allocations are updated atomically for tracked products.

### 3.4 Goods receipt reversals (G-08)

Posted goods receipts can be reversed via `document_reversals` (`REVERSAL_DOCUMENT_TYPES = ('GOODS_RECEIPT', 'GOODS_ISSUE')`). Reversal marks the receipt `REVERSED` without deleting history, writes compensating ledger entries, and reverses the corresponding valuation movement.

---

## Chapter 4 — Sales workflow

### 4.1 Sales order lifecycle

Sales order statuses (`SO_STATUSES`):

```
DRAFT → SUBMITTED → APPROVED → PARTIALLY_FULFILLED → FULLY_FULFILLED
  │         │           │
  └─────────┴───────────┴──→ CANCELLED
```

Line discounts support `SO_DISCOUNT_TYPES`: `NONE`, `PERCENT`, and `AMOUNT`. Customers are company-scoped and deactivated rather than hard-deleted.

### 4.2 Approval and stock reservation

- Creating a `DRAFT` or `SUBMITTED` sales order does **not** reserve stock.
- Approving a sales order reserves stock in the selected warehouse:
  - `inventory_balances.reserved_qty` increases by the reserved quantity (ordered quantity, or available quantity if smaller depending on availability checks).
  - Because `available_qty = on_hand_qty - reserved_qty`, reserved units can no longer be committed to other sales orders.
  - Database check constraint `reserved_qty <= on_hand_qty` prevents over-reservation.
- Low-stock and out-of-stock notifications are emitted inside the same transaction when stock crosses configured thresholds.

### 4.3 Partial fulfilment and cancellation

- Sales orders can be fulfilled across multiple goods issues (`PARTIALLY_FULFILLED` → `FULLY_FULFILLED`).
- Cancelling an approved sales order releases unissued `reserved_qty`.

---

## Chapter 5 — Goods issue

### 5.1 Dispatch workflow

Goods issues (`goods_issues`, statuses: `POSTED`, `REVERSED`) record outbound dispatch of goods against an `APPROVED` or `PARTIALLY_FULFILLED` sales order.

Each line references the source `sales_order_line_id` and records the issued quantity plus optional tracking fields (`batch_number`, `serial_numbers_json`, `bin_id`).

### 5.2 Stock deduction and reserved quantity handling

When a goods issue posts atomically:

1. `inventory_balances.on_hand_qty` decreases by the issued quantity.
2. `inventory_balances.reserved_qty` decreases by the corresponding reserved quantity.
3. If `on_hand_qty` would drop below `0`, or `reserved_qty` would exceed `on_hand_qty`, the transaction is blocked and rolled back (`negative_stock_policy = 'BLOCK'`).
4. A permanent `stock_ledger` entry is written with `movement_type = 'SALES_ISSUE'` and negative `quantity_delta`.
5. `valuation_service.apply_outgoing_cost()` records Cost of Goods Sold (COGS) using the carrying average unit cost at issue time. Historical COGS is **never** recalculated by later receipts.
6. For batch/expiry-tracked products, allocation follows **FEFO (First-Expired, First-Out)** and blocks expired or unavailable stock. For serial-tracked products, serial numbers transition to `ISSUED` and cannot be issued twice.

### 5.3 Goods issue reversals

Posted goods issues can be reversed through `document_reversals`, marking the issue `REVERSED`, writing compensating stock ledger entries, restoring stock balance, and posting compensating valuation movements.

---

## Chapter 6 — Warehouse transfers

### 6.1 Transfer lifecycle

Inter-warehouse stock transfers (`stock_transfers`, `TRANSFER_STATUSES`) move inventory between two active warehouses within the **same company**:

```
DRAFT → SUBMITTED → APPROVED → PARTIALLY_RECEIVED → FULLY_RECEIVED
  │         │           │
  └─────────┴───────────┴──→ CANCELLED
```

Source and destination warehouses must be distinct and belong to the same company.

### 6.2 Two-step dispatch and receipt stages

| Stage | Source Warehouse Effect | Destination Warehouse Effect | In-Transit / Ledger / Costing |
| --- | --- | --- | --- |
| **1. Dispatch** | `on_hand_qty` decreases by dispatched qty. | Unchanged. | `TRANSFER_OUT` ledger entry written; serials move to `IN_TRANSIT`; `apply_outgoing_cost()` records carrying cost. |
| **2. Receipt** | Unchanged. | `on_hand_qty` increases by accepted qty. | `TRANSFER_IN` ledger entry written; `apply_incoming_cost()` preserves source unit cost so company-wide inventory value is neither created nor destroyed; dispatch batch/serial identity is recovered automatically. |

### 6.3 Accepted, rejected and in-transit validation

- For every transfer line, `in_transit_qty` is computed as dispatched minus previously accepted and rejected quantities.
- Receipt validation enforces: `accepted_qty + rejected_qty <= in_transit_qty`. Exceeding in-transit raises a conflict error (`TransferConflictError`).
- When all lines have zero remaining in-transit quantity and full receipt is satisfied, the transfer transitions to `FULLY_RECEIVED`.

---

## Chapter 7 — Stock adjustments

### 7.1 Adjustment types and reason codes

Direct stock adjustment records (`stock_adjustments`) use:

- `ADJUSTMENT_TYPES`: `OPENING_STOCK`, `ADJUSTMENT`
- `ADJUSTMENT_STATUSES`: `DRAFT`, `POSTED`, `CANCELLED`
- `ADJUSTMENT_REASON_CODES`: `CYCLE_COUNT`, `DAMAGED`, `EXPIRED`, `FOUND`, `THEFT_LOSS`, `DATA_CORRECTION`, `REVERSAL`

### 7.2 Stock adjustment approval workflow (G-07)

Adjustment requests (`stock_adjustment_requests`) enforce maker–checker governance:

- `ADJUSTMENT_REQUEST_TYPES`: `INCREASE`, `DECREASE`
- `ADJUSTMENT_REQUEST_STATUSES`: `PENDING_APPROVAL`, `APPROVED`, `REJECTED`, `CANCELLED`
- `ADJUSTMENT_REQUEST_REASON_CODES`: `CYCLE_COUNT`, `DAMAGED`, `EXPIRED`, `FOUND`, `THEFT_LOSS`, `DATA_CORRECTION`

**Strict Segregation of Duties (Implemented):** In `stock_adjustment_approval_service.py`, a user **cannot approve their own request** (`req.requested_by_id == actor.id` is rejected by the backend).

On approval inside one atomic transaction:

1. Positive (`INCREASE`) requests write `ADJUSTMENT_IN` and call `apply_incoming_cost()`.
2. Negative (`DECREASE`) requests write `ADJUSTMENT_OUT`, verify non-negative stock, and call `apply_outgoing_cost()`.
3. Both emit immutable `audit_events` entries and notifications.

### 7.3 Cycle counting (G-14)

Cycle count sessions (`cycle_count_sessions`, scopes: `FULL_WAREHOUSE`, `SELECTED_PRODUCTS`) move through:

```
DRAFT → IN_PROGRESS → PENDING_REVIEW → COMPLETED
  └──────────────────────────────────→ CANCELLED
```

Count variances generate stock adjustment requests that must pass through the same approval workflow (including no self-approval) before modifying `on_hand_qty`.

### 7.4 Opening stock and costing

Opening stock (`movement_type = 'OPENING_STOCK'`) initializes quantities in a warehouse. Legacy stock created without historical cost remains explicitly flagged (`is_valued = False`, `average_unit_cost = None`) in `inventory_cost_balances` until an authorized Company Admin or Super Admin records an opening cost.

---

## Chapter 8 — Returns

### 8.1 Purchase returns (returning goods to a supplier)

- Table: `purchase_returns` and `purchase_return_lines`.
- Statuses (`RETURN_STATUSES`): `DRAFT`, `POSTED`, `CANCELLED`.
- Must reference an existing `purchase_order_id`, `goods_receipt_id`, `supplier_id` and `warehouse_id` within the same company.
- Posting a purchase return:
  1. Validates returned quantity does not exceed returnable received quantity.
  2. Deducts `on_hand_qty` (blocked if it would become negative).
  3. Writes a `PURCHASE_RETURN` stock ledger entry.
  4. Calls `apply_outgoing_cost()` to reverse inventory value.
  5. Deducts tracked batch/serial/bin quantities atomically.

### 8.2 Sales returns (receiving goods back from a customer)

- Table: `sales_returns` and `sales_return_lines`.
- Statuses (`RETURN_STATUSES`): `DRAFT`, `POSTED`, `CANCELLED`.
- Must reference an existing `sales_order_id`, `goods_issue_id`, `customer_id` and `warehouse_id` within the same company.
- Supports `damaged_serial_numbers_json` so damaged returned serials are marked `DAMAGED` rather than `AVAILABLE` for resale.
- Posting a sales return:
  1. Increases `on_hand_qty` for accepted sellable quantities.
  2. Writes a `SALES_RETURN` stock ledger entry.
  3. Calls `apply_incoming_cost()` to restore inventory value (using original issue cost where available).
  4. Restores batch/serial/bin traceability records.

### 8.3 Limitations

- Returns cannot be hard-deleted; cancellations preserve the historical document with `cancelled_at` and `cancel_reason`.
- Credit notes, supplier refund accounting and full general-ledger (GL) posting are **not implemented** (deferred outside current scope).

---

## Chapter 9 — Inventory costing and valuation

### 9.1 Moving Weighted Average Cost (WAC) — Implemented

StockPilot implements perpetual costing per `(company_id, warehouse_id, product_id)` using **pure `Decimal` arithmetic**:

- Quantities: **4 decimal places (`Q4 = 0.0001`)**.
- Unit costs and total values: **6 decimal places (`Q6 = 0.000001`)**, rounded with `ROUND_HALF_UP`.

**Incoming Receipt Formula:**

```
new_avg_cost = ((existing_qty × existing_avg_cost) + (received_qty × unit_cost)) / new_qty
```

where `new_qty = existing_qty + received_qty`.

**Outgoing Issue Rule:**

- Issues record COGS at the current carrying `average_unit_cost`.
- Future receipts **never** retroactively recalculate historical COGS.

### 9.2 Worked WAC example

| Step | Event | Qty Change | Unit Cost | Resulting Qty | Resulting Value | New WAC |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Opening Receipt (GRN-1) | `+100.0000` | `50.000000` | `100.0000` | `5,000.000000` | `50.000000` |
| 2 | Second Receipt (GRN-2) | `+50.0000` | `80.000000` | `150.0000` | `9,000.000000` | `60.000000` |
| 3 | Sales Issue (GI-1) | `-40.0000` | `60.000000` (COGS: `2,400.000000`) | `110.0000` | `6,600.000000` | `60.000000` |
| 4 | Third Receipt (GRN-3) | `+90.0000` | `70.000000` | `200.0000` | `12,900.000000` | `64.500000` |

Verification of Step 2: `((100 × 50) + (50 × 80)) / 150 = (5000 + 4000) / 150 = 60.000000`.
Verification of Step 4: `((110 × 60) + (90 × 70)) / 200 = (6600 + 6300) / 200 = 64.500000`.

### 9.3 Valuation integration across modules

| Operation | Valuation Action |
| --- | --- |
| Goods Receipt | `apply_incoming_cost()` recalculates warehouse WAC |
| Goods Issue | `apply_outgoing_cost()` records COGS at carrying WAC |
| Transfer Dispatch | `apply_outgoing_cost()` deducts carrying cost from source |
| Transfer Receipt | `apply_incoming_cost()` carries source cost into destination (value-neutral) |
| Purchase Return | `apply_outgoing_cost()` reverses value of returned stock |
| Sales Return | `apply_incoming_cost()` restores accepted sellable value |
| Adjustment Approval | `INCREASE` → `apply_incoming_cost()`; `DECREASE` → `apply_outgoing_cost()` |
| GRN / GI Reversal | Posts compensating valuation movement reversing the original cost effect |

Every `inventory_valuation_movements` row is linked to its `stock_ledger_entry_id` with a unique company-scoped `idempotency_key` (`uq_inv_val_mov_company_idem`).

### 9.4 Known costing gaps and unsupported scenarios

- **FIFO, LIFO and Standard Costing** are **not implemented** (Moving WAC only).
- **Landed cost allocation** (freight, duties, customs split across PO lines) is **not implemented**.
- Historical stock created before costing remains `is_valued = False` until an admin sets an opening cost.

---

## Chapter 10 — Stock ledger

### 10.1 Purpose and immutability

The `stock_ledger` table is the single immutable historical record of every physical stock movement. PostgreSQL trigger **`trg_stock_ledger_immutable`** (created in migration `0010_create_inventory_management.py`) blocks `UPDATE` and `DELETE` operations on `stock_ledger`. Corrections are always recorded as new compensating entries (for example, `ADJUSTMENT_REVERSAL`), never by editing past rows.

Similarly, **`trg_audit_events_immutable`** (migration `0018`) enforces append-only immutability on `audit_events`.

### 10.2 Movement types (`MOVEMENT_TYPES`)

| Movement Type | Direction | Triggering Operation |
| --- | --- | --- |
| `OPENING_STOCK` | `+` | Initial warehouse balance load |
| `PURCHASE_RECEIPT` | `+` | Posted goods receipt accepted qty |
| `SALES_ISSUE` | `-` | Posted goods issue qty |
| `TRANSFER_OUT` | `-` | Stock transfer dispatch from source warehouse |
| `TRANSFER_IN` | `+` | Stock transfer receipt accepted qty at destination |
| `ADJUSTMENT_IN` | `+` | Approved positive stock adjustment |
| `ADJUSTMENT_OUT` | `-` | Approved negative stock adjustment |
| `SALES_RETURN` | `+` | Posted sales return (sellable qty) |
| `PURCHASE_RETURN` | `-` | Posted purchase return |
| `ADJUSTMENT_REVERSAL` | `+/-` | Compensating reversal entry |

### 10.3 Ledger integrity constraints and reconciliation

Each `stock_ledger` row records: `previous_on_hand`, `new_on_hand`, `quantity_delta` (`!= 0`), `previous_reserved`, `new_reserved`, `reference_type`, `reference_id`, `idempotency_key`, `reason_code`, `transaction_date`, `created_by_id`, and optional `reversed_entry_id`.

Database constraints guarantee `previous_on_hand >= 0`, `new_on_hand >= 0`, `previous_reserved >= 0`, `new_reserved >= 0`, and `quantity_delta != 0`. At any point, summing `quantity_delta` per `(company_id, warehouse_id, product_id)` reconciles directly with `inventory_balances.on_hand_qty`.

---

## Chapter 11 — Business validations and edge cases

| Scenario | Enforced System Behaviour |
| --- | --- |
| **Insufficient stock** | Sales approval/issue, transfer dispatch, purchase return and negative adjustments reject requests that would violate `on_hand_qty >= 0` or `reserved_qty <= on_hand_qty` (`negative_stock_policy = 'BLOCK'`). |
| **Duplicate transactions** | Idempotency keys (`idempotency_key`) and unique constraints prevent duplicate ledger entries, duplicate valuation movements and duplicate scheduled report executions. |
| **Partial receipts** | GRN and Transfer receipt lines track cumulative received quantities; PO/transfer stays in `PARTIALLY_RECEIVED` until all lines complete. |
| **Rejected quantities** | Rejected units on GRN or transfer receipt are recorded for traceability but are excluded from sellable `on_hand_qty`. |
| **Invalid warehouse assignments** | Inactive warehouses and cross-company warehouses are rejected. Warehouse Managers/Staff cannot query or transact outside assigned warehouses. |
| **Negative stock prevention** | Enforced at both service layer and PostgreSQL check constraints (`ck_inventory_balances_on_hand_non_negative`, `ck_inventory_balances_reserved_le_on_hand`). |
| **Concurrent stock operations** | On PostgreSQL, balance and cost rows are locked using `SELECT ... FOR UPDATE` inside atomic transactions so concurrent receipts, issues or transfers cannot race or produce negative balances. |
| **Invalid status transitions** | Service layer rejects illegal state jumps (e.g., receiving a `DRAFT` PO, approving a `CANCELLED` SO, self-approving an adjustment request). |

---

## Chapter 12 — Operational examples

### 12.1 End-to-end Purchase-to-Stock example

1. **Manager** creates PO `PO-0001` for `100` units of SKU `BOLT-M8` at `10.00` INR in `WH-MAIN` → status `DRAFT`.
2. **Company Admin** approves `PO-0001` → status `APPROVED`; `incoming_qty` becomes `100.0000` (`on_hand_qty = 0`, `available_qty = 0`).
3. **Staff** posts GRN-1 with `60` accepted and `5` rejected → `on_hand_qty = 60.0000`, `available_qty = 60.0000`, `incoming_qty = 35.0000` (65 processed against PO line); `PURCHASE_RECEIPT` ledger entry written for `+60`; WAC set to `10.000000`; PO status becomes `PARTIALLY_RECEIVED`.
4. **Staff** posts GRN-2 with remaining `35` accepted → `on_hand_qty = 95.0000`, `incoming_qty = 0.0000`; PO status becomes `FULLY_RECEIVED`.

### 12.2 Sales Reservation and Goods Issue example

1. Starting balance in `WH-MAIN`: `on_hand_qty = 95.0000`, `reserved_qty = 0`, `available_qty = 95.0000`.
2. **Manager** creates SO `SO-0001` for `40` units → no reservation yet (`available_qty` stays `95.0000`).
3. **Company Admin** approves `SO-0001` → `reserved_qty = 40.0000`, `available_qty = 55.0000`. A second SO attempting to reserve `60` units sees only `55.0000` available.
4. **Staff** posts GI-1 for `40` units → `on_hand_qty = 55.0000`, `reserved_qty = 0.0000`, `available_qty = 55.0000`; `SALES_ISSUE` ledger entry `-40.0000`; COGS recorded at `40 × 10.000000 = 400.000000`; SO status becomes `FULLY_FULFILLED`.

### 12.3 Two-Step Warehouse Transfer example

1. Starting balance: `WH-MAIN` has `55.0000` (`WAC = 10.000000`), `WH-EAST` has `0.0000`.
2. Transfer `TR-0001` created and approved for `20` units from `WH-MAIN` → `WH-EAST`.
3. **Dispatch:** `WH-MAIN` drops to `35.0000` (`TRANSFER_OUT -20`); `in_transit_qty` on `TR-0001` line is `20.0000`; carrying value `200.000000` leaves `WH-MAIN`.
4. **Receipt:** `WH-EAST` accepts `18` and rejects `2` → `WH-EAST` rises to `18.0000` (`TRANSFER_IN +18`, `WAC = 10.000000`, value `180.000000`); `in_transit_qty` drops to `0`; `TR-0001` completes as `FULLY_RECEIVED`.

### 12.4 Cycle Count Variance & Maker–Checker Approval example

1. System shows `on_hand_qty = 35.0000` in `WH-MAIN`; physical count finds `33.0000` (variance `-2.0000`).
2. **Warehouse Manager** submits adjustment request (`DECREASE`, `2.0000`, reason `CYCLE_COUNT`) → status `PENDING_APPROVAL`.
3. If the same manager attempts to approve their own request → **rejected** (segregation of duties).
4. **Company Admin** (different user) approves the request → `on_hand_qty` becomes `33.0000`, `ADJUSTMENT_OUT -2.0000` written to `stock_ledger`, COGS/loss movement recorded via `apply_outgoing_cost()`, audit event logged.

---

## Version history

| Version | Date | Author | Notes |
| --- | --- | --- | --- |
| 1.0 | 24 December 2026 | StockPilot AI | Initial publication verified against StockPilot codebase (`0001`–`0030`). |
