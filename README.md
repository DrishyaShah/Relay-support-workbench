# Relay Support Workbench

**A cited documentation assistant and staff workbench for webhook support.**

A customer asks why a webhook stopped arriving. Relay answers from its product docs, or helps the customer share the relevant chat turn with support. A staff engineer can open the case, inspect a seeded delivery, and see what the evidence supports before replying.

The project uses a fictional webhook product and synthetic delivery records. The chat, staff sign-in, support handoff, and evaluation tools run end to end.

## Try the demo

| Open | Try |
| --- | --- |
| [Customer workspace](http://127.0.0.1:3000/) | Ask **“How long does routine signing-secret rotation overlap last?”** Then ask **“What about emergency revocation?”**, open a citation, and share only the follow-up with support. |
| [Staff workbench](http://127.0.0.1:3000/support) | Sign in, confirm exactly what the customer shared, then open the seeded **Northstar** case and inspect `del_northstar`, an outbound HTTP `401`. |
| [Evaluation dashboard](http://127.0.0.1:3000/evaluations) | Compare recorded model runs on routing, evidence coverage, grounding, latency, and tokens. Open a case to inspect both answers and their sources. |

The customer handoff shares a transcript. The three seeded cases separately demonstrate the delivery inspector with Northstar (`401`), Cedar (`429`), and Beacon (timeout).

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

- **Cited chat.** MiniLM ranks passages by meaning, and SQLite BM25 ranks them by keyword match. Reciprocal rank fusion combines the two ranked lists. Follow-up questions use recent context to form a standalone search query. The answer can cite only passages the run received.
- **Selective handoff.** The customer previews the turns they share. The API saves that selection, and a separate staff session is required to open the case. Delivery access in the demo is scoped to the case’s fixture workspace.
- **Evidence-led diagnosis.** Relay reads the HTTP result and retry schedule from the delivery record. For common failures, it supplies required checks from approved docs and lets the model select one additional approved check.
- **Repeatable experiments.** Staff can compare models on the same versioned cases. **Fixed evidence** supplies the same passages to both models. **Full pipeline** includes regular query rewriting and retrieval. Offline review grades the captured answer without adding a review call to live chat.

## What the evaluations found

| Experiment | Observed result |
| --- | --- |
| Delivery diagnosis | Across four repeated cases, answers needing revision fell from **4 to 0**, and provider-reported tokens fell from **8,388 to 3,657**. The timeout case now preserves uncertainty when receiver logs have no matching record. |
| Chat model comparison | Both models routed **3 of 3** fixed-evidence cases correctly and passed grounding review on **2 of 2** answerable cases. Two baseline requests in the recorded full-pipeline run hit provider rate limits and are shown as incomplete. |
| MiniLM startup warmup | In one local Playwright comparison, the first cited answer went from **9.28 s** to **1.27 s**. API readiness went from **0.94 s** to **8.00 s** because the encoder loaded during startup. |

The runs use synthetic cases and small samples. See the [diagnosis baseline](frontend/app/evaluations/release-baseline.json), [diagnosis rerun](frontend/app/evaluations/release-report.json), and [recorded chat comparisons](frontend/app/evaluations/chat-examples.json).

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

Open [Relay](http://127.0.0.1:3000). Next.js forwards `/api` requests to FastAPI on port 8000. [Backend health](http://127.0.0.1:8000/api/health) shows database, index, and model configuration. Set `RELAY_WARM_RETRIEVAL=true` in the backend environment to load the encoder during startup.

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
