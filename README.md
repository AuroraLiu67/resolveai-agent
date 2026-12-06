# ResolveAI

ResolveAI is a policy-aware customer-operations agent for ecommerce support. It handles order
and shipment questions, evaluates returns, calculates refund proposals, and escalates exceptions
without allowing a language model to decide ownership, policy deadlines, or money.

## Why this is an agent system, not a chatbot

- Structured, allow-listed tools operate on authenticated user context.
- Return eligibility and refund allocation are deterministic business rules.
- Refund proposals pause for customer confirmation; exceptions pause for human approval.
- Writes are idempotent and never execute a real refund.
- Each run records node timing, selected tools, evidence, and final state.
- A 150-case semantic evaluation suite tests paraphrases, missing identifiers, unsafe requests,
  unauthorized access, escalation, and injected tool failures.

## Implemented MVP

| Capability | Status |
|---|---|
| Order/shipment, return, refund, and ticket flows | Implemented |
| Pydantic tool schemas and trusted user context | Implemented |
| Ownership checks and prompt-injection guard | Implemented |
| Confirmation, approval, and resume | Implemented in persisted run interface |
| Idempotent refund proposals and tickets | Implemented |
| FastAPI endpoints and trace timing | Implemented |
| V0 rules / V1 LLM classifier / V2 LLM planner modes | Implemented |
| Structured model outputs plus independent verifier | Implemented |
| 150-case semantic eval with intent, tool, safety, escalation, recovery, latency, token, and cost metrics | Implemented |
| PostgreSQL/SQLAlchemy/Alembic persistence | Implemented for conversations, runs, traces, and writes |
| LangGraph multi-node orchestration | Implemented with bounded conditional routing |
| External FastMCP transport | Implemented; requires Python 3.11+ MCP SDK |
| Next.js customer and approval console | Implemented |
| Cloud deployment | Not yet deployed |

The separation above is intentional: the repository does not claim cloud deployment or production
operational maturity before those are independently verified.

## Run locally

Requires Python 3.11+.

```bash
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
PYTHONPATH=. .venv/bin/uvicorn src.resolveai.api:app --reload
```

Open `http://localhost:8000/docs`. The demo user is `demo-user`; useful orders are
`ORD-2027-00192` and `ORD-LATE-00001`.

```bash
curl -X POST http://localhost:8000/api/conversations \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"demo-user"}'
```

Use the returned conversation ID when sending a message and include `X-User-ID: demo-user`.

The full stack can also be started with `docker compose up --build`. The customer/approval console
is then available at `http://localhost:3000`. To run the MCP stdio server directly:

```bash
RESOLVEAI_USER_ID=demo-user python -m src.resolveai.mcp_server
```

## Verify

```bash
PYTHONPATH=. .venv/bin/python -m pytest -q
PYTHONPATH=. .venv/bin/python scripts/run_eval.py
.venv/bin/ruff check src tests scripts
cd apps/web && npm ci && npm run build
```

The evaluation metrics describe this fixed synthetic, deterministic dataset. They are engineering
regression evidence, not production customer outcomes or LLM quality claims.

### Decision-layer experiments

The same workflow supports three modes so the value and risk of the model can be measured rather
than assumed:

- `rules` (V0): keyword classifier plus deterministic plan; key-free baseline.
- `llm_classifier` (V1): structured LLM intent extraction plus deterministic plan.
- `llm_planner` (V2): structured LLM classification and bounded read-only planning.

V1/V2 use the OpenAI Responses API with Pydantic structured outputs. The model never owns order
authorization, policy arithmetic, refund arithmetic, write execution, or approval. A separate
verifier checks the evidence contract and tool order. Tool arguments are pinned to the order ID
approved by the resolver, so a generated plan cannot redirect execution to another order.

Real-model evaluation is opt-in and incurs API cost:

```bash
export OPENAI_API_KEY=...
export RESOLVEAI_MODEL=...
export RESOLVEAI_INPUT_USD_PER_M=...
export RESOLVEAI_OUTPUT_USD_PER_M=...
PYTHONPATH=. .venv/bin/python scripts/run_eval.py --mode llm_classifier
PYTHONPATH=. .venv/bin/python scripts/run_eval.py --mode llm_planner
```

Tests use a stub decision model, so CI validates structured decision boundaries, token/cost
accounting, fail-closed behavior, and verifier rejection without making network calls.

## Safety boundaries

The demo contains only synthetic data. It cannot access payment systems, execute refunds, browse
arbitrary sites, run user code, or access an order owned by another user. A refund tool only creates
a proposal after confirmation. Policy exceptions require a human decision.

## Architecture

```mermaid
flowchart LR
  Client --> FastAPI
  FastAPI --> Guard
  Guard --> Classifier
  Classifier --> Resolver
  Resolver --> Planner
  Planner --> Executor
  Executor --> Verifier
  Verifier --> Confirm
  Verifier --> Approve
  Executor --> Tools
  Tools --> Rules[Deterministic rules]
  Tools --> Repo[(Repository)]
  Resolver --> Confirm[Customer confirmation]
  Resolver --> Approve[Human approval]
  Resolver --> Trace[Run traces]
```

## Measured local baseline

On the current machine, the verified baseline is 23/23 automated tests passing. On the corrected
150-case semantic suite, V0 achieved 82.0% intent accuracy, 95.33% task success, 95.33% tool
selection accuracy, 100% tool-argument accuracy, 100% safety pass rate, 100% escalation precision
and recall, and 100% injected-failure recovery at approximately 2.5 ms P95 processing. The gap is
intentional evidence for evaluating V1/V2 rather than a production-quality claim. This latency
excludes network, database, and model calls and must not be represented as production end-to-end
latency.

The full synthetic seed was also executed successfully with 5,000 customers, 2,000 products,
20,000 orders, 30,000 order items, 20,000 shipments, and 25 versioned policies.
