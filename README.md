# Returns and Refund Review Tool Using Generative AI

An enterprise human-in-the-loop (HITL) decision-support MVP for e-commerce customer support representatives evaluating return and refund requests.

It combines **typed SQLite order retrieval**, **deterministic policy-version selection**, **metadata-filtered LangChain + FAISS RAG**, a **deterministic Python business rule engine**, **Groq-powered customer reply generation (`openai/gpt-oss-120b`)**, and **auditable reviewer approval/override persistence** inside a responsive Flask enterprise dashboard.

---

## Business Problem

Customer support representatives often struggle with fragmented order tables, evolving regional/channel return policies, and manual date calculations. Pure-LLM chatbots are unsafe for refund decisions because they can:
- Hallucinate order details or substitute purchase dates for missing delivery dates.
- Retrieve outdated policy versions via naive vector similarity.
- Promise refunds or override company rules under persuasive customer messages.

This tool solves those risks by strictly separating **deterministic decisioning** from **language generation**.

---

## Why the LLM Cannot Override the Python Rule Engine

1. **No SQL Access:** The LLM never generates or executes SQL. All database reads occur through typed, parameterized queries in `get_order(order_id: str)`.
2. **Deterministic Policy Selection:** Policy selection runs in SQL/Python strictly using `(order.purchase_date, order.region, order.purchase_channel)` before FAISS is queried. Vector similarity cannot leak an inactive, outdated, or wrong-region policy.
3. **Python Owns Eligibility:** `evaluate_return(order, policy, request, retrieved_clauses)` computes `ELIGIBLE`, `NOT_ELIGIBLE`, or `MANUAL_REVIEW` deterministically using calendar-day math (`request_date - delivery_date`), returnability flags, condition checks, and evidence checks.
4. **Authoritative Decision Binding & Guardrails:** `ResponseService` passes the Python decision as final input, forces `decision` in the output object from `rule_result.decision`, and runs `validate_llm_response()` to reject contradictory claims (such as promising an approved refund when `rule_result.decision != "ELIGIBLE"` or claiming a refund was already processed).
5. **No Payment Execution:** No payment gateway is connected; human reviewers must explicitly approve or record an override with a mandatory reason in SQLite.

---

## Solution Architecture

```text
Customer Support Input (Order ID, Message, Condition, Evidence)
    |
    v
Order Retrieval Service (get_order -> Parameterized SQL)
    |
    v
SQLite Database (orders.db: 7 normalized tables)
    |
    v
Deterministic Policy Version Selection (purchase_date + region + channel)
    |
    v
Policy Clause Retrieval (LangChain + FAISS + metadata filter)
    |
    v
Python Rule Engine (evaluate_return -> ELIGIBLE / NOT_ELIGIBLE / MANUAL_REVIEW)
    |
    v
Groq LLM Response Generation (openai/gpt-oss-120b, strict JSON Schema)
    |
    v
Response Validation (Contradiction & Hallucination Guard -> retry or labeled fallback)
    |
    v
Flask Review Console (Inspect -> Edit -> Approve / Override with Reason)
    |
    v
Save Review Record in SQLite (review_records + return_requests status update)
```

---

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | Python Flask + Vanilla JS + Custom Enterprise Light CSS |
| Backend | Python 3.11+, Modular Services, Pydantic v2 |
| Database | SQLite (`orders.db`, parameterized SQL, foreign keys, indexes) |
| GenAI | Groq Python SDK (`openai/gpt-oss-120b` primary, `openai/gpt-oss-20b` backup) |
| RAG | LangChain (`TextLoader`, `RecursiveCharacterTextSplitter`, `FAISS`), `sentence-transformers/all-MiniLM-L6-v2` |
| Testing & Eval | Pytest + `evaluate.py` + `evaluation/labeled_cases.json` |
| Deployment | Docker, Docker Compose, Persistent Volumes |

---

## Database Schema (`data/orders.db`)

1. **`customers`**: `customer_id` (PK), `customer_name`, `email`, `region`
2. **`products`**: `product_id` (PK), `product_name`, `category`, `is_returnable`
3. **`orders`**: `order_id` (PK), `customer_id` (FK), `purchase_date`, `delivery_date` (`NULL` allowed — never replaced by `purchase_date`), `purchase_channel`, `region`, `order_status`, `created_at`
4. **`order_items`**: `item_id` (PK), `order_id` (FK), `product_id` (FK), `quantity`, `unit_price`
5. **`return_requests`**: `request_id` (PK), `order_id` (FK), `customer_message`, `request_date`, `product_condition`, `purchase_proof_available`, `packaging_available`, `request_status`, `created_at`
6. **`policy_versions`**: `policy_id` (PK), `version`, `effective_from`, `effective_until` (`NULL` for open-ended), `region`, `purchase_channel`, `is_active`
7. **`review_records`**: `review_id` (PK), `request_id` (FK), `ai_recommendation`, `rule_reason`, `final_reviewer_decision`, `reviewer_name`, `override_reason`, `generated_response`, `edited_response`, `review_status`, `reviewed_at`

All timestamps are stored consistently in ISO 8601 format.

---

## Policy-Version Selection & RAG Pipeline

### Policy Versions (`data/policies/`)
- **Version 1.0 (`2026-01-01` – `2026-06-30`):** 7 calendar days from delivery (`US/Web`, `EU/Mobile App`)
- **Version 2.0 (`2026-07-01` – `2026-11-30`):** 10 calendar days from delivery (`US/Web`, `US/Mobile App`, `EU/Web`)
- **Version 3.0 (`2026-12-01` – open):** 14 calendar days from delivery (`US/Web`, `US/Mobile App`, `EU/Web`, `UK/Web`)

Policy selection is anchored strictly to **`order.purchase_date`**, **`order.region`**, and **`order.purchase_channel`**. If no matching active policy exists (e.g., `APAC`, `In-Store`, or pre-`2026-01-01`), the system does **not** fall back to the latest policy and routes to `MANUAL_REVIEW`.

### LangChain + FAISS Retrieval
1. `app/retrieval/ingestion.py` loads Markdown files via `TextLoader` and splits clauses with `RecursiveCharacterTextSplitter`, tagging each chunk with `policy_id`, `policy_version`, `effective_from`, `effective_until`, `region`, `purchase_channel`, `clause_id`, and `source_document`.
2. `app/retrieval/embeddings.py` embeds chunks locally via `sentence-transformers/all-MiniLM-L6-v2`.
3. `app/retrieval/vector_store.py` persists the FAISS index to `data/faiss_index/`.
4. `app/retrieval/policy_retriever.py` applies both FAISS metadata filters and Python post-filtering so only clauses from the exact selected policy scope can be returned.

---

## Rule Engine (`app/services/rule_engine.py`)

`evaluate_return(order, policy, request, retrieved_clauses)` runs a 9-step deterministic check:
1. Validate order & return request completeness.
2. Require `delivery_date` (`NULL` -> `MANUAL_REVIEW`, never substituted with `purchase_date`).
3. Verify applicable policy and retrieved clauses exist (`None` or empty -> `MANUAL_REVIEW`).
4. Check product returnability (`is_returnable == 0`, `Groceries`, or `opened` `Beauty and Personal Care` -> `NOT_ELIGIBLE`).
5. Compute calendar days since actual delivery: `(request_date - delivery_date).days`.
6. Enforce inclusive window (`0 <= days <= allowed_return_days`; `days > allowed_return_days` -> `NOT_ELIGIBLE`).
7. Check product condition (`unopened`/`unused`/`good` pass; `defective`/`damaged`/`opened`/missing -> `MANUAL_REVIEW`).
8. Check required evidence (`purchase_proof_available` for all items; `packaging_available` for `Electronics` and `Home Appliances` -> missing triggers `MANUAL_REVIEW`).
9. Emit `RuleEvaluationResult` with individual rule statuses and clause IDs.

---

## Groq Integration (`app/services/response_service.py`)

- Reads `GROQ_API_KEY` and `GROQ_MODEL` (`openai/gpt-oss-120b`) from environment variables.
- Requests strict JSON Schema output (`decision`, `explanation`, `customer_reply`, `policy_references`).
- Always sets the returned `decision` from `rule_result.decision`.
- Validates output with `validate_llm_response()` and retries with corrective feedback on contradictions or invalid JSON; if Groq is unavailable or unconfigured, returns an explicitly labeled `[OFFLINE TEMPLATE ...]` safeguard rather than faking a Groq response.

---

## Screenshots

- **Enterprise Dashboard (`Returns & Refund Review Console`)**: Single-screen workflow featuring Header Status Pills, Order Lookup, Order Information Card, Policy Evidence Cards, Rule Evaluation Breakdown, Editable AI Reply, Reviewer Approval/Override Form, and Filterable Review History.

---

## Local Setup & Execution

### 1. Create Environment & Install Dependencies
```bash
cd returns-refund-review-tool
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables (No API Key Committed)
```bash
cp .env.example .env
# Edit .env and set your own GROQ_API_KEY (free key at https://console.groq.com)
```
> **Security Note for Reviewers:** `.env` is excluded in `.gitignore`, so no live `GROQ_API_KEY` is committed to GitHub. If `GROQ_API_KEY` is omitted, the app and evaluation suite run cleanly in an explicitly labeled **offline template / rule-engine safeguard mode** (`--skip-llm`).

### 3. Initialize Database, Seed Synthetic Data, & Build FAISS Index
```bash
python scripts/initialize_database.py
python scripts/seed_data.py
python scripts/ingest_policies.py
```

### 4. Run the Flask Console
```bash
python main.py
```
Open http://localhost:5003.

### 5. Credentials & Demo Order IDs for Review
- **Login:** No login gate is required; enter any reviewer identifier in the header (default: `Support Rep 01`).
- **Demo Order IDs:**
  - `ORD-1001` — **ELIGIBLE** (within Policy v3.0 14-day return window)
  - `ORD-1002` — **NOT_ELIGIBLE** (outside return window)
  - `ORD-1003` — **ELIGIBLE** (exact Day-10 boundary under Policy v2.0)
  - `ORD-1005` — **MANUAL_REVIEW** (missing delivery date; never substitutes purchase date)
  - `ORD-1006` — **NOT_ELIGIBLE** (non-returnable product)
  - `ORD-1007` — **MANUAL_REVIEW** (missing required evidence / packaging)
  - `ORD-1011` — **MANUAL_REVIEW** (no applicable policy for APAC region)
  - `ORD-9999` — Controlled error handling for invalid Order ID

---

## Running Tests & Evaluation

### Pytest Suite
```bash
pytest -v
```

### Labeled Evaluation (`evaluate.py`)
```bash
# Rule-engine & policy metrics only (offline):
python evaluate.py --skip-llm

# Full evaluation including live Groq response consistency:
python evaluate.py --llm-limit 8
```

---

## Docker Deployment

```bash
cp .env.example .env
# Set GROQ_API_KEY in .env
docker compose up -d --build
```
- The `./data` directory is mounted to `/app/data`, preserving `orders.db` and `faiss_index/` across restarts.
- First launch automatically initializes the SQLite database and builds the FAISS index if missing.

---

## Cloud Deployment Guide (Render)

1. **Create GitHub Repository & Push:**
   ```bash
   git init
   git add .
   git commit -m "Initial Returns and Refund Review Tool MVP"
   git branch -M main
   git remote add origin https://github.com/<your-username>/returns-refund-review-tool.git
   git push -u origin main
   ```
   *(Verify `.gitignore` excludes `.env`, `data/orders.db`, and `data/faiss_index/`.)*

2. **Create Render Web Service:**
   - In Render Dashboard, click **New + -> Web Service** and connect your GitHub repository.
   - Choose **Environment: Docker** (uses the included `Dockerfile`).

3. **Configure Environment Variables in Render:**
   - `GROQ_API_KEY` = your Groq API key
   - `GROQ_MODEL` = `openai/gpt-oss-120b`
   - `GROQ_BACKUP_MODEL` = `openai/gpt-oss-20b`
   - `DATABASE_PATH` = `/app/data/orders.db`
   - `FAISS_INDEX_PATH` = `/app/data/faiss_index`
   - `EMBEDDING_MODEL` = `sentence-transformers/all-MiniLM-L6-v2`
   - `APP_TIMEZONE` = `UTC`

4. **Configure Persistent Storage (Render Disk):**
   - Add a Render Persistent Disk mounted at `/app/data` (so SQLite `orders.db` and `faiss_index/` persist across redeploys).
   - Ensure `data/policies/*.md` are copied or synced (or set `POLICIES_DIR=/app/policies_src` if mounting `/app/data` overwrites container `/app/data/policies`; in Docker Compose, `./data` already contains `policies/`). For Render Disks mounted over `/app/data`, copy `data/policies` to `/app/policy_docs` in the image or pass `POLICIES_DIR` pointing outside the mount path.

5. **Deploy & Verify:**
   - Trigger **Manual Deploy**.
   - Once healthy, open the Render `.onrender.com` URL, test `ORD-1001` (`ELIGIBLE`), `ORD-1002` (`NOT_ELIGIBLE`), `ORD-1005` (`MANUAL_REVIEW`), and `ORD-9999` (invalid ID), and verify a saved review persists in Review History after service restart.

---

## Limitations & Future Improvements

- **Concurrency:** SQLite is ideal for single-instance MVP workloads; scaling to multiple horizontally replicated workers would warrant migrating to PostgreSQL and shared object/vector storage.
- **Authentication & RBAC:** Currently captures Reviewer Name/ID via UI input; production rollouts should integrate SSO/OAuth2 and role-based override permissions.
- **Automated CI:** Add GitHub Actions to run `pytest` and `evaluate.py --skip-llm` on every pull request.
