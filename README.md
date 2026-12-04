# Relay Support Workbench

**An evidence-grounded AI support assistant and staff workbench for a fictional webhook delivery service.**

I built Relay to take a support case from the first question to staff investigation. A customer gets a cited answer and chooses which turns to share. A staff engineer can then inspect recorded delivery evidence. The product docs and delivery records are synthetic so the workflow is reproducible.

[Inspect a diagnosis result](frontend/app/evaluations/release-report.json) · [Compare recorded model runs](frontend/app/evaluations/chat-examples.json)

## What changed after testing

| Experiment | Result |
| --- | --- |
| **Delivery diagnosis** | Across four repeated fixture cases, answers needing revision went from **4 to 0**, and provider-reported tokens went from **8,388 to 3,657**. [Baseline](frontend/app/evaluations/release-baseline.json) · [Rerun](frontend/app/evaluations/release-report.json) |
| **First-answer latency** | A local Playwright comparison measured **9.28 s → 1.27 s** to the first cited answer after moving MiniLM loading to startup. API readiness took **0.94 s → 8.00 s**. |

One timeout answer passed its automated checks while treating missing receiver logs as proof that the event never ran. Offline review caught the contradiction. I changed diagnosis so the server supplies the recorded facts, required checks, and citations. For supported failure types, the model can select one additional approved check.

These results come from small synthetic evals and a local browser benchmark. The dashboard also shows the provider rate limits that left two baseline cases incomplete in the recorded full-pipeline run.

## How it works

```mermaid
flowchart LR
    V["Customer or staff browser"] --> N["Next.js workspace"]
    N -->|"/api on the same origin"| A["FastAPI"]
    A --> P["PostgreSQL · chats, sessions, cases, evals, limits"]
    A --> R["Hybrid retrieval · MiniLM + SQLite BM25"]
    R --> D["Versioned Relay documentation"]
    A --> G["Groq or OpenAI"]
```

- **Retrieve and cite.** MiniLM finds passages by meaning, and SQLite BM25 finds them by keyword. Reciprocal rank fusion combines their rankings. Follow-ups use recent context to form a standalone search query, and the server checks that each citation refers to a passage supplied for that answer.
- **Hand off with consent.** The customer previews and selects which turns to share. FastAPI stores that selection for signed-in staff. The demo inspector uses separately seeded, workspace-scoped deliveries for HTTP `401`, `429`, and timeouts.
- **Isolate changes in evals.** Fixed-evidence runs give both models the same passages and resolved question. Full-pipeline runs include the normal rewrite and retrieval steps. Offline review grades saved answers without adding a review call to live chat.
- **Bound model traffic.** PostgreSQL-backed counters enforce visitor and shared provider limits. Query rewrites and retries count as outbound attempts, and staff evals get a separate allowance within the shared limit.

## Run locally

You’ll need **Python 3.14**, **Node.js 26**, Docker with Compose, and a Groq API key for live chat and diagnosis. The evaluation dashboard displays saved results and can be explored without running a live model.

**Terminal 1 · Backend**

From the repo root, create the virtual environment and start PostgreSQL.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
docker compose up -d --wait
python -m alembic upgrade head
python -m scripts.build_relay_index --download-model
```

Put your key in `GROQ_API_KEY` in the local `.env`. To try the staff workbench, provision a staff account and seed the demo cases before starting the API. The account command prompts for a password of at least 15 characters.

```bash
python -m scripts.manage_relay_staff create you@example.com
python -m scripts.seed_relay_delivery_demo
python -m uvicorn src.relay.api:app --host 127.0.0.1 --port 8000
```

**Terminal 2 · Frontend**

```bash
cd frontend
npm ci
npm run dev
```

With both servers running, open `http://127.0.0.1:3000` and follow the walkthrough below. Next.js forwards `/api` requests to FastAPI on port 8000. The local backend health endpoint at `http://127.0.0.1:8000/api/health` shows database, index, and model configuration. Set `RELAY_WARM_RETRIEVAL=true` in the backend environment to load the encoder during startup.

### Walk through a support case

1. In the customer workspace at `/`, ask **“How long does routine signing-secret rotation overlap last?”** Follow up with **“What about emergency revocation?”**, inspect a citation, and share just the follow-up.
2. In the staff workbench at `/support`, sign in and confirm that the case contains the selected turn. Then open the seeded **Northstar** case and inspect delivery `del_northstar`, which returned HTTP `401`.
3. In the evaluation dashboard at `/evaluations`, compare the original and revised timeout diagnoses, then open an individual model comparison to inspect its answer and sources.

## Verify the project

```bash
# From the repo root, with .venv active and the frontend dependencies installed
python -m pip install -r requirements-test.txt
python -m scripts.validate_relay
python -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

For the deterministic customer-to-staff browser test, install Chromium once and keep the local PostgreSQL service running. The test starts isolated servers and uses a temporary database.

```bash
npm --prefix frontend exec -- playwright install chromium
python -m scripts.smoke_relay_browser
```

Use `python -m scripts.evaluate_relay_release` to rerun the live diagnosis benchmark. It calls the configured model provider and writes results to the ignored `evaluations/results/` directory.

## Where to look in the code

| Path | What to read |
| --- | --- |
| [`frontend/app/`](frontend/app/) | Docs and chat, staff workbench, public dashboard, and evaluation lab |
| [`src/relay/`](src/relay/) | Auth, conversations, retrieval, provider limits, diagnosis, and evaluations |
| [`relay/knowledge/`](relay/knowledge/) | The versioned product docs that power citations |
| [`relay/fixtures/`](relay/fixtures/) | Synthetic webhook scenarios and delivery evidence |
| [`evaluations/relay-golden-chat-v1.json`](evaluations/relay-golden-chat-v1.json) | Labeled chat cases with expected outcomes and evidence |
| [`Dockerfile`](Dockerfile) | Backend image that builds the search index from its bundled docs |
