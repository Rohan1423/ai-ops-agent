# AI Business Operations Agent

[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-Frontend-61DAFB?logo=react&logoColor=0B1220)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agent-7C3AED)](https://langchain-ai.github.io/langgraph/)

A full-stack, agentic AI application for querying business data, retrieving organizational knowledge, and proposing approval-gated operational actions.

The application combines a React dashboard, FastAPI APIs, LangGraph workflows, MCP tools, PostgreSQL, pgvector, and Docker Compose.

> **Live demo:** Add your deployed URL here after deployment.
>
> **Demo GIF:** Add `docs/demo.gif` and update the demo section below.

## Demo

### Agent chat and human approval

> Replace this section with an actual screenshot or GIF once the application is running.
>
> Recommended image: `docs/screenshots/agent-approval.png`

```text
![Agent approval flow](docs/screenshots/agent-approval.png)
```

### Dashboard

```text
![Operations dashboard](docs/screenshots/dashboard.png)
```

### Knowledge search

```text
![Knowledge search](docs/screenshots/knowledge.png)
```

You can generate screenshots or a GIF from the following demo flow:

1. Ask for low-stock products and the reorder policy.
2. Request restocking for the lowest-stock product.
3. Approve or reject the purchase order in the approval card.
4. Open the Dashboard and Operations tabs.
5. Upload or search a knowledge document.

## Features

- Conversational agent for sales, inventory, customers, tickets, procurement, and policy questions
- Read-only business tools for sales aggregation and inventory queries
- Read-only SQL execution with statement validation, PostgreSQL read-only transactions, statement timeout, and row limits
- LangGraph workflow with conditional routing and a maximum step budget
- Human approval before purchase orders, emails, ticket creation, and ticket updates
- Rejection feedback returned to the agent for adaptation
- PostgreSQL-backed conversation checkpoints and resumable approval workflows
- MCP server exposing the same business tools as LangGraph and external MCP clients
- RAG ingestion with 800-character paragraph-aware chunks
- Local BM25-inspired retrieval or OpenAI vector embeddings
- Optional BGE cross-encoder reranking
- Dashboard with KPIs and Recharts visualizations
- Operations view for tickets, purchase orders, email outbox, inventory, and audit logs
- Audit log for tool arguments, outcomes, and approval actor
- Docker Compose health checks and environment-based production validation
- Unit tests for SQL guardrails, RAG ranking, graph routing, approvals, and retries

## Architecture

```text
React + TypeScript + Recharts
             |
             | REST /api/*
             v
FastAPI
  |-- LangGraph agent workflow
  |-- REST routes
  |-- Human approval/resume endpoints
  |
  |-- MCP client ------------------------> MCP Server
  |                                           |
  |-- SQLAlchemy async ----------------------+
                                              |
                                              v
                              PostgreSQL 16 + pgvector
                              business data, embeddings,
                              audit log, graph checkpoints
```

### Runtime flow

```text
START
  |
  v
agent
  |-- no tool call ----------------------> END
  |-- read-only tool --------------------> tools -> agent
  `-- sensitive tool -> approval interrupt
                            |-- approve -> tools -> agent
                            `-- reject  -> agent with feedback
```

### Service ports

| Service | Port | Purpose |
|---|---:|---|
| Frontend | 3000 | React application through nginx |
| Backend | 8002 externally / 8000 in Docker network | FastAPI REST API |
| MCP | 8001 | Streamable HTTP MCP tools |
| PostgreSQL | 5432 | Business data and pgvector |

Database, backend, and MCP ports are bound to loopback by the provided Compose configuration.

## Tech Stack

| Area | Technologies |
|---|---|
| Frontend | React 18, TypeScript, Vite, Recharts, nginx |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy async |
| Agent | LangGraph, LangChain, OpenAI or Anthropic chat models |
| Tools | MCP/FastMCP, LangChain MCP adapters |
| Database | PostgreSQL 16, pgvector |
| RAG | Hash embeddings, OpenAI embeddings, BM25-inspired lexical scoring, BGE reranking |
| Deployment | Docker, Docker Compose |
| Testing | Pytest |

## Repository Structure

```text
backend/
  app/
    agent/         LangGraph workflow, LLM factory, tool loading
    api/           Agent, dashboard, operations, and knowledge endpoints
    mcp_server/    FastMCP HTTP server
    services/      Business tools and RAG implementation
    models.py      SQLAlchemy models
    db.py          Async database engine and initialization
    config.py      Environment and production settings
  scripts/         RAG evaluation
  tests/           Pytest suite
frontend/
  src/
    components/    Chat, dashboard, operations, and knowledge UI
    api.ts         Typed frontend API client
docker-compose.yml
```

## Prerequisites

- Docker Desktop or Docker Engine with Compose
- An OpenAI or Anthropic API key
- Python 3.11+ for local backend development
- Node.js 20+ for local frontend development

## Quick Start with Docker

1. Copy the example environment file:

```bash
cp .env.example .env
```

2. Set a strong PostgreSQL password and a valid LLM API key in `.env`.

3. Start all services:

```bash
docker compose up --build
```

4. Open:

- Application: <http://localhost:3000>
- API documentation: <http://localhost:8002/docs>
- MCP endpoint: <http://localhost:8001/mcp>

To stop the stack:

```bash
docker compose down
```

To stop the stack and remove the database volume:

```bash
docker compose down -v
```

> Do not run `docker compose down -v` if you need to preserve seeded or uploaded data.

## Local Development

### 1. Start PostgreSQL

```bash
docker compose up db -d
```

### 2. Start the backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export DATABASE_URL="postgresql+asyncpg://ops:replace-me@localhost:5432/ops"
export OPENAI_API_KEY="your-api-key"
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Optional MCP server:

```bash
export USE_MCP=true
export MCP_URL=http://localhost:8001/mcp
python -m app.mcp_server.server
```

### 3. Start the frontend

```bash
cd frontend
npm install
npm run dev
```

The Vite development application is available at <http://localhost:5173>.

## Environment Variables

See [`.env.example`](.env.example) for the complete template.

| Variable | Purpose |
|---|---|
| `POSTGRES_PASSWORD` | PostgreSQL password used by Compose |
| `DATABASE_URL` | Async SQLAlchemy database URL |
| `LLM_PROVIDER` | `openai` or `anthropic` |
| `LLM_MODEL` | Provider model name |
| `OPENAI_API_KEY` | OpenAI LLM or embedding key |
| `ANTHROPIC_API_KEY` | Anthropic LLM key |
| `EMBEDDINGS_PROVIDER` | `local` or `openai` |
| `RAG_RERANKER` | `bge` or `none` |
| `USE_MCP` | Load tools through MCP when enabled |
| `MCP_URL` | MCP streamable HTTP endpoint |
| `MAX_AGENT_STEPS` | Maximum LangGraph agent iterations |
| `SEED_DEMO_DATA` | Seed demo business and policy data |
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins |

## Example Workflows

### Inventory and policy

```text
Which products are low on stock, and what does our policy say about reordering?
```

The agent combines inventory and RAG results without running a write tool.

### Purchase order approval

```text
Restock the lowest-stock product according to the reorder playbook.
```

The agent checks inventory and procurement policy, proposes `create_purchase_order`, and pauses for human approval.

### Ticket and email actions

```text
List urgent tickets and draft an email update to the oldest ticket's customer.
```

Any write action is shown in the approval card and executed only after approval.

## MCP Integration

The MCP server exposes the shared business tool implementations.

Example MCP client configuration:

```json
{
  "mcpServers": {
    "business-ops": {
      "url": "http://localhost:8001/mcp"
    }
  }
}
```

The MCP client retries connection failures five times. In development, it falls back to in-process tools if MCP remains unavailable. Production refuses to start with MCP enabled if the server cannot be reached.

## RAG Evaluation

The project uses:

- Paragraph-aware 800-character chunks
- No chunk overlap
- Local BM25-inspired candidate ranking
- OpenAI `text-embedding-3-small` vectors when enabled
- Optional `BAAI/bge-reranker-base` cross-encoder reranking

On the included 13-query, five-document seed-policy evaluation:

| Retriever | MRR | Recall@1 | NDCG@3 |
|---|---:|---:|---:|
| BM25-inspired | 0.9231 | 0.8462 | 0.9432 |
| BGE reranking | 0.9615 | 0.9231 | 0.9716 |

Run the evaluation:

```bash
cd backend
.venv/bin/python scripts/evaluate_rag.py
```

These metrics cover reranking over the seeded documents and are not a substitute for representative production evaluation.

## Testing

Run backend tests:

```bash
cd backend
source .venv/bin/activate
pytest -q
```

Build the frontend:

```bash
cd frontend
npm ci
npm run build
```

Current tests cover SQL guardrails, chunking, ranking, metrics, reranker scoring, step limits, approval resume, and write retry behavior.

## API Overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health/live` | Process liveness |
| `GET` | `/api/health/ready` | Database and agent readiness |
| `POST` | `/api/agent/chat` | Send a message and run the agent |
| `POST` | `/api/agent/approve` | Approve or reject a paused action |
| `GET` | `/api/dashboard/summary` | Dashboard KPIs and charts |
| `GET` | `/api/inventory` | Inventory records |
| `GET` | `/api/tickets` | Support tickets |
| `GET` | `/api/purchase-orders` | Purchase orders |
| `GET` | `/api/emails` | Email outbox |
| `GET` | `/api/audit` | Tool audit records |
| `GET` | `/api/knowledge/documents` | Indexed document sources |
| `POST` | `/api/knowledge/ingest` | Ingest document text |
| `GET` | `/api/knowledge/search` | Search the knowledge base |

## Security and Production Notes

- The application has no built-in login or role-based authorization.
- Approval decisions are not currently bound to individual identities.
- `send_email` creates an outbox record; it does not deliver email.
- The startup schema creation is suitable for development, but production requires versioned database migrations.
- Configure HTTPS, identity-aware authentication, authorization, secrets management, rate limiting, and MCP authentication before public deployment.
- Production rejects missing LLM keys, demo seeding, default database passwords, wildcard CORS, and non-HTTPS/public-unsafe CORS settings.
- Back up PostgreSQL data and test restore procedures.

## Future Improvements

- User authentication and role-based approvals
- Identity-bound audit and approval records
- Idempotency keys and write-operation recovery
- Real email provider integration
- MCP authentication
- Alembic migrations
- Distributed tracing and structured metrics
- RAG evaluation dashboard
- Streaming agent responses
- Kubernetes or managed-container deployment
- Conversation message summarization and retention policies

