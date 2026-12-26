# Rust and Python RAG comparison

Step A, 2026-12-26. Written by `backend/scripts/compare_rag.py`.

**Result: no differences** in 272 cases (26 evaluation questions, 3 vectors each, plus 13 difficult inputs, 2 no-result questions, a sweep of 173 stored chunks and 6 near-duplicate cases).

## What was compared

The real, unmodified Rust service and the Python RAG, both through FastAPI, on one disposable copy of the local knowledge tables. A fake OpenRouter on the same machine replaced the paid one, so the answers are made up. For every case it compared:

- the full response: status, answer, flags, and each source with its page and score
- everything sent to the model provider: embedding request, model names, settings, and the full prompt with its chunks in order

Each engine was asked twice per case to check that it is repeatable.

Vectors used for each evaluation question:

- **exact**: a stored chunk embedding
- **blend**: a mix of two stored chunk embeddings
- **weak**: a stored chunk embedding diluted with noise, close to the thresholds

## Did the test exercise real retrieval?

| Check | Result |
|---|---|
| Evaluation cases where both engines sent a prompt | 78 of 78 |
| Chunks sent per evaluation case | 5 to 6 |
| Cases with chunks below 0.35 similarity, kept by keyword search | 110 |
| Different sources returned | 173, from 173 stored chunks |
| Cases answered with a refusal phrase | 26 of 78 |
| Requests | 1088 in 19 seconds |

## Evaluation questions

Chunks are the number sent to the model for each vector. The vectors are chosen so that chunks are always found, so the numbers do not show whether a question can be answered.

| ID | Question | Chunks (exact / blend / weak) | Differences |
|---|---|---|---|
| E01 | What roles exist in StockPilot and what is each role's scope? | 6 / 6 / 6 | None |
| E02 | What technology stack does StockPilot use for backend, frontend, and database? | 6 / 6 / 6 | None |
| E03 | If a Company Admin uploads a valid 2 MB PNG product image in production, will it be saved to Cloud Run's ephemeral local disk or rejected with HTTP 503? | 6 / 6 / 6 | None |
| E04 | What do the flags track_batches, track_serials, and track_expiry control on a product record? | 6 / 6 / 6 | None |
| E05 | How does StockPilot handle over-receiving on a Goods Receipt and what override fields are recorded? | 6 / 6 / 6 | None |
| E06 | How does Sales Order approval handle insufficient stock and overrides? | 6 / 6 / 6 | None |
| E07 | How many failed login attempts trigger a temporary lockout and what HTTP status code is returned? | 6 / 6 / 6 | None |
| E08 | What image formats and maximum file size are allowed for product image uploads? | 6 / 6 / 6 | None |
| E09 | Are multi-factor authentication (MFA) and single sign-on (SSO) implemented in StockPilot? | 6 / 6 / 6 | None |
| E10 | Why are invitation emails not sent in production and where can emails be inspected locally? | 6 / 6 / 6 | None |
| E11 | What is the moving weighted average cost (WAC) formula and do direct stock adjustments post valuation movements? | 6 / 6 / 6 | None |
| E12 | How are damaged serial numbers handled during a sales return? | 6 / 6 / 6 | None |
| E13 | What HTTP status codes are returned for cross-company access attempts and how many warehouses can warehouse_staff be assigned to? | 6 / 6 / 6 | None |
| E14 | Does StockPilot support FIFO costing and moving weighted average costing? | 6 / 6 / 6 | None |
| E15 | What happens when a buyer sends back broken individually tracked items they previously purchased? | 6 / 6 / 6 | None |
| E16 | What is the capital city of Mars? | 6 / 6 / 5 | None |
| E17 | How do I configure a Kubernetes Istio service mesh for StockPilot autoscaling? | 6 / 6 / 6 | None |
| E18 | How much does StockPilot's Enterprise Stripe subscription plan cost per seat? | 6 / 6 / 6 | None |
| E19 | How do goods receipt reversals affect purchase orders and the immutable stock ledger? | 6 / 6 / 6 | None |
| E20 | How does StockPilot ensure idempotency on goods receipts and goods issues during retries? | 6 / 6 / 6 | None |
| E21 | When stock is running short, can a manager still force-approve a customer order? | 6 / 6 / 6 | None |
| E22 | What does the document_reversals table store when a GRN or GI is reversed? | 6 / 6 / 6 | None |
| E23 | Why wouldn't a newly invited teammate get an activation message in the live deployed app? | 6 / 6 / 6 | None |
| E24 | What are the differences between a superadmin and a company_admin regarding company_id? | 6 / 6 / 5 | None |
| E25 | What is StockPilot's guaranteed uptime SLA percentage and financial penalty credit policy? | 6 / 6 / 6 | None |
| E26 | How do I enable GraphQL federation subscriptions in StockPilot? | 6 / 6 / 6 | None |

## Difficult inputs

| Input | Chunks | Differences |
|---|---|---|
| top_k 1 | 1 | None |
| top_k 3 | 3 | None |
| top_k 4 | 4 | None |
| top_k 20 | 8 | None |
| accented letters | 6 | None |
| non-Latin script | 6 | None |
| only stop words | 6 | None |
| operators and quotes | 6 | None |
| identifiers | 6 | None |
| spaces and line breaks | 6 | None |
| control character at the end | 6 | None |
| more than 24 search words | 6 | None |
| longest question | 6 | None |

## No-result questions

Expected from both: the fixed "not enough information" answer, no sources, and no call to the chat model.

| Question | Differences |
|---|---|
| zzqx vvkw jjhp | None |
| qqqq | None |

## Sweep over every stored chunk

One case per chunk: one to three of its words as the question, an exact or weak vector, and the default or largest number of results.

Cases: 173. Differences: None.

## Near-duplicate chunks

The real knowledge data has no near-duplicate chunks, so a few were added to the disposable copy for these last cases.

Cases: 6. Differences: None.

## What this does not show

- How good the real answers are, or how much their wording varies. That needs the paid step B.
- Behaviour with OpenRouter's real speed, limits and errors.
- The minimum keyword score of 0.08 at work. When this was written, every keyword match in the data scored at least 0.29, so that limit never rejects anything in either engine.
- That production uses the same settings and knowledge data as this test, which used the default settings and the local copy.

## Step B: findings from the real answers

Written by hand after the paid run on 2026-12-26 (26 questions, 102 calls, $0.0140). The full answers are in `docs/rag-comparison-paid.md`. Running the free comparison into this file again would remove this section.

Both engines answered all 26 questions, all within 30 seconds, with the same sources in the same order. The grounded or insufficient-evidence label matched for 25 of 26.

### 1. Inline citations that do not match the retrieved sources

The same five questions are affected in **both** engines. The model writes these citations in the answer text. The source list below each answer is correct, because it is built from the retrieved chunks.

| Question | Cited in the answer | Problem |
|---|---|---|
| E06 | SP-KB-04, pp. 5–6 | Page 5 was retrieved, page 6 was not |
| E13 | SP-KB-05, p. 17 | There is no SP-KB-05 |
| E14 | SP-KB-04, p. 10 | SP-KB-04 was not retrieved and has only 8 pages |
| E15 | SP-KB-05, p. 8 | There is no SP-KB-05 |
| E21 | SP-KB-02, p. 5 | Pages 4 and 6 were retrieved, page 5 was not |

All ten answers were still labelled "Grounded", because neither engine checks inline citations.

### 2. Similar answers with different grounded labels

E20: both engines said that the excerpts do not explain how idempotency works, and cited the same page. Rust's answer was labelled "Insufficient evidence" and Python's "Grounded".

The cause is wording, not a difference between the engines. Both look for the same fixed phrases. Rust's answer contained one of them ("does not provide enough information"). Python's said "I cannot provide a detailed answer on this topic based on the available information", which matches none. The labels could just as easily be the other way round in another run.

### 3. E21: wrong answer in both engines

Question: "When stock is running short, can a manager still force-approve a customer order?"

Both engines answered "Yes, a manager can force-approve a customer order". That is wrong for a Warehouse Manager: only Super Admins and Company Admins can approve sales orders, with or without a stock override.

- **Knowledge base:** SP-KB-01, sections 8.2 and 10.3.
- **Code:** `SO_ADMIN_ROLES` in `backend/app/models/roles.py`, enforced by `require_so_admin_with_csrf`.

Section 10.3 was among the retrieved sources, so the model had the correct rule. Both answers mention an "authorized admin" but still say yes to "a manager", and both were labelled "Grounded".

**Status:** none of these is fixed. Both engines share the behaviour, so any fix should cover both.
