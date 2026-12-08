AI-Powered Enterprise Knowledge Assistant

An AI-powered enterprise support assistant backend that combines **LLM-driven chat**, a **structured onboarding flow**, **RAG-based knowledge retrieval**, and **persistent conversation history** — all exposed through a synchronous HTTP endpoint and a streaming WebSocket.

The assistant is built around the idea of a **"Digital Twin"**: every employee who connects is guided through a one-time onboarding that captures company context (name, industry, departments, goals, etc.). That context is persisted and can later be used to ground AI responses in the employee's specific company reality.

---

## Table of Contents

- [Key Features](#key-features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Domain Models & Database Schema](#domain-models--database-schema)
- [State Management](#state-management)
- [WebSocket Protocol](#websocket-protocol)
- [Onboarding Flow](#onboarding-flow)
- [Chat Flow](#chat-flow)
- [RAG / Knowledge Base](#rag--knowledge-base)
- [Environment Configuration](#environment-configuration)
- [Getting Started](#getting-start)
- [Database Migrations (Alembic)](#database-migrations-alembic)
- [Seeding Onboarding Questions](#seeding-onboarding-questions)
- [Testing](#testing)
- [API Reference](#api-reference)

---

## Key Features

| Feature | Description |
|---|---|
| **Employee ID validation** | The first message the user sends must contain a valid employee code (`DT/EMP/000001`) that exists in the `employee_ids` reference table. Invalid codes never reach the LLM. |
| **LLM-powered onboarding** | Active onboarding questions are fetched from the database and appended to the assistant's first response. The user's free-text answers are extracted into structured JSON by the LLM, validated for completeness, and persisted to `onboarding_answers`. |
| **Company-detail flattening** | When onboarding completes, the collected answers are flattened into a typed `company_details` row (single-value columns + JSONB arrays) for efficient querying. |
| **Streaming WebSocket chat** | Real-time token-by-token streaming of AI responses over a WebSocket connection. No full payload round-trip per token — the client receives `token` frames as they arrive and a final `end` frame. |
| **Session-based conversation history** | Every user and assistant message is persisted to `chat_messages` with an incrementing `sequence_number` so the full conversation can be reconstructed at any time. |
| **Session ID validation** | The server issues a UUID `session_id` on the user's first validated message. Every subsequent message must include this id; the server validates it belongs to the active session. |
| **RAG infrastructure** | A pgvector-backed vector store and Gemini embedding model are wired and ready for retrieval-augmented generation over company documents. |
| **Database-driven configuration** | Onboarding questions are stored in the database (not hardcoded), so they can be added, edited, reordered, or deactivated without deploying code. |
| **Versioned schema migrations** | All schema changes go through Alembic migrations — no `create_all` at runtime. |
| **Repository pattern** | Every table has a dedicated repository class, keeping all SQLAlchemy logic out of the service layer. |

---

## Tech Stack

### Core

- **Python 3.12+**
- **FastAPI 0.128** — ASGI web framework (HTTP + WebSocket)
- **Uvicorn 0.39** — lightning-fast ASGI server
- **Pydantic 2.13 / pydantic-settings 2.11** — schema validation & settings management

### AI / LLM

- **Google Gemini** (`gemini-3.8-flash`) — primary chat model
- **Google Gemini Embeddings** (`gemini-embedding-001`) — embedding model for RAG
- **LangChain 0.3** — LCEL chains, prompt templates, retrievers
- **LangChain Google GenAI 2.1** — Gemini provider integration
- **LangChain Postgres 0.0.17** — pgvector vector store adapter

### Data Layer

- **PostgreSQL 17** with **pgvector** — relational database + vector storage
- **SQLAlchemy 2.0** — ORM with Declarative Base & `Mapped` typed columns
- **asyncpg 0.31 / psycopg 3.2** — PostgreSQL drivers
- **Alembic 1.16** — schema migration tool

### Infrastructure

- **Docker Compose** — local Postgres + pgvector container
- **python-dotenv** — `.env` file loading

---

## Architecture

The project follows a **layered / clean architecture** with a clear separation of concerns:

```
┌──────────────────────────────────────────────────────────────────┐
│                         Presentation Layer                        │
│                                                                   │
│  HTTP  (POST /chat)          WebSocket  (ws://host/ws/chat)       │
│  app/api/routes/chats/        app/api/routes/chats/ws_chat.py     │
│  chat.py                      ws_chat.py                          │
└──────────────┬───────────────────────────────┬────────────────────┘
               │                               │
               ▼                               ▼
┌──────────────────────────────────────────────────────────────────┐
│                          Service Layer                            │
│                                                                   │
│  EmployeeValidationService  →  validates employee ID (regex+DB)  │
│  OnboardingService          →  question fetch, LLM extraction,   │
│                                 answer persistence                │
│  ChatService                →  LLM chain (invoke / astream)        │
│  ChatSessionService         →  session + message persistence     │
│  app/services/                                                    │
└──────────────┬───────────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                       Infrastructure Layer                        │
│                                                                   │
│  Databases / Repositories    LLM                RAG               │
│  app/Infrastructure/         app/Infrastructure/ app/Infrastructure/
│  databases/repositories/     llm/              rag/               │
│  • onboarding_repo            • gemini.py       • embeddings.py   │
│  • onboarding_answer_repo      • prompts.py     • vector_store.py
│  • company_detail_repo                             • retriever.py│
│  • chat_session_repo                                │
│  • chat_message_repo                                 │
│  • employee_id_repo                                  │
└──────────────┬───────────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                          Domain Layer                             │
│                                                                   │
│  SQLAlchemy ORM models (app/domain/models/)                       │
│  • OnboardingQuestion     • OnboardingAnswer                      │
│  • CompanyDetail          • ChatSession                           │
│  • ChatMessage            • EmployeeId                            │
└──────────────┬───────────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                        Database (PostgreSQL 17)                   │
│                        + pgvector extension                        │
└──────────────────────────────────────────────────────────────────┘
```

### Design Principles

1. **Layered isolation** — Routes know nothing about SQLAlchemy; services know nothing about HTTP/WebSocket framing; repositories know nothing about business logic.
2. **Repository pattern** — Every table's data access is encapsulated in a repository. Services receive repositories via dependency injection (supporting testing with mocks).
3. **Pydantic schemas for the wire** — All WebSocket messages (incoming and outgoing) are validated through strict Pydantic models with `ConfigDict(extra="forbid")`, so malformed payloads are rejected before they reach business logic.
4. **Database as source of truth** — Onboarding questions are stored in the database, not hardcoded. Schema changes go through Alembic migrations only.
5. **No `create_all` at startup** — The FastAPI startup hook deliberately avoids creating tables; Alembic owns the schema.

---

## Project Structure

```
.
├── alembic.ini
├── docker-compose.yml
├── requirements.txt
├── README.md
├── alembic/
│   ├── env.py                          # Alembic config wired to app settings & Base.metadata
│   └── versions/                      # Versioned migration scripts
│       ├── …-8e7f429891dd_create_onboarding_questions_table.py
│       ├── …-129c2b96a541_create_onboarding_answers_table.py
│       ├── …-650fc1d234cb_create_company_details_table.py
│       ├── …-4e5f6_add_session_id_to_onboarding_answers.py
│       ├── …-e5f6a7_create_chat_sessions_and_chat_messages.py
│       ├── …-f4ef59e32f91_create_employee_ids_table_with_seed_data.py
│       ├── …-31509f46e38a_add_employee_id_to_onboarding_answers.py
│       └── …-291054a402b1_drop_onboarding_answer_id_and_add_…py
├── app/
│   ├── main.py                         # FastAPI app factory & router wiring
│   ├── api/
│   │   └── routes/chats/
│   │       ├── chat.py                 # POST /chat (sync, non-streaming)
│   │       └── ws_chat.py              # ws://… /ws/chat (state machine)
│   ├── core/
│   │   └── config.py                  # Settings (pydantic-settings, .env)
│   ├── database/
│   │   ├── base.py                     # SQLAlchemy DeclarativeBase
│   │   └── session.py                 # Engine + SessionLocal + get_db()
│   ├── domain/
│   │   └── models/                     # SQLAlchemy ORM models
│   ├── Infrastructure/
│   │   ├── databases/
│   │   │   └── repositories/           # Repository per table
│   │   ├── llm/
│   │   │   ├── gemini.py               # Gemini chat model factory
│   │   │   └── prompts.py              # ChatPromptTemplate definitions
│   │   ├── rag/
│   │   │   ├── embeddings.py           # Gemini embedding model
│   │   │   ├── retriever.py            # Vector store retriever
│   │   │   └── vector_store.py         # PGVector vector store
│   │   │   └── tools/                 # (Reserved for agent tools)
│   ├── schemas/
│   │   └── ws.py                       # WebSocket Pydantic schemas
│   └── services/                       # Business logic orchestration
│       ├── chat_services.py
│       ├── chat_session_service.py
│       ├── employee_validation_service.py
│       └── onboarding_service.py
├── bruno/                              # Bruno REST client collections
├── docs/                               # Design & migration docs
├── scripts/
│   └── init_db.py                      # DB init + onboarding seed
└── tests/
    └── test_websocket.py
```

---

## Domain Models & Database Schema

Six tables underpin the system:

| Table | PK | Purpose |
|---|---|---|
| `employee_ids` | `id` (serial) | Reference table of valid employee codes (`DT/EMP/000001`) with `is_active` flag. Seeded via migration. |
| `onboarding_questions` | `id` (serial) | Configurable onboarding questions. Each has a `question_key` (stable identifier), `question_text`, `display_order`, `category`, `description`, and `is_active`. |
| `onboarding_answers` | `id` (UUID) | One row per onboarding session. `answers` is a `JSONB` map of `question_key → answer`. `status` is `incomplete` / `complete`. Links to `chat_sessions.id` via `session_id` and stores the validated `employee_id`. |
| `company_details` | `id` (UUID) | Flattened, typed projection of a completed onboarding. Single-value answers are typed columns (`company_name`, `industry`, `employee_count`, `business_model`); multi-value answers are JSONB arrays (`operating_countries`, `products_services`, `primary_customers`, `departments_teams`, `challenges_goals`, `info_type`). FK to `onboarding_answers.id`. |
| `chat_sessions` | `id` (UUID) | One row per conversation. Stores `employee_id`, `first_message` (for preview without a join), `title`, and timestamps. |
| `chat_messages` | `id` (UUID) | Individual user or assistant messages within a session. Has `session_id` FK, `role` (`user` / `assistant`), `content`, and `sequence_number` for deterministic ordering. `ON DELETE CASCADE` from `chat_sessions`. |

### Entity Relationships

```
employee_ids (reference)
      │
      │ validated during first message
      ▼
chat_sessions ──< chat_messages
      │
      │ session_id
      ▼
onboarding_answers ────< company_details
```

---

## State Management

The WebSocket chat endpoint (`/ws/chat`) maintains a **per-connection state machine**. Each WebSocket connection has its own `session_state` dict:

```python
session_state = {
    "employee_id": None,       # Validated employee code
    "onboarding_shown": False,  # Have onboarding questions been sent?
    "onboarding_pending": True,# Is onboarding still in progress?
    "answer_id": None,         # OnboardingAnswer row UUID
    "answers": {},              # Accumulated extracted answers (dict)
    "session_id": None,         # ChatSession UUID (issued on first msg)
    "first_message": None,      # The user's very first raw message
}
```

### State Transitions

```mermaid
stateDiagram-v2
    [*] --> AwaitingEmployeeID
    AwaitingEmployeeID --> OnboardingActive : valid employee code
    AwaitingEmployeeID --> AwaitingEmployeeID : invalid / missing (error frame)
    OnboardingActive --> OnboardingActive : partial answers (onboarding_required frame)
    OnboardingActive --> ChatReady : all answered (onboarding_complete frame)
    ChatReady --> ChatReady : message + valid session_id (token frames + end)
    ChatReady --> ChatReady : invalid session_id (error frame, connection stays open)
    ChatReady --> [*] : WebSocket disconnect
    OnboardingActive --> [*] : WebSocket disconnect
    AwaitingEmployeeID --> [*] : WebSocket disconnect
```

### Key state rules

1. **First message** → Validate employee ID against `employee_ids`. If invalid, send error text and **stay in the same state** (the connection remains open for retry).
2. **Validated first message** → Issue `session_id` (UUID), create `onboarding_answers` + `chat_sessions` rows immediately, emit onboarding questions, set `onboarding_pending = True`.
3. **Onboarding pending** → Every incoming message is treated as an **answer attempt**, not forwarded to the AI. The LLM extracts structured answers; missing ones trigger `onboarding_required`; complete answers trigger `onboarding_complete`.
4. **Onboarding complete** → `session_id` is now required on every subsequent message. The server validates the UUID and that it matches the stored value; mismatched or missing IDs produce an `error` frame without closing the connection.
5. **Post-onboarding** → Messages stream to the Gemini model token-by-token; the full text is then persisted as both a user and an assistant message.

This state is **in-memory and per-connection** — it is not persisted across reconnections. Persisted state lives in the database (`chat_sessions`, `chat_messages`, `onboarding_answers`).

---

## WebSocket Protocol

**Endpoint:** `ws://<host>/ws/chat`

All messages use a JSON envelope: `{"type": <type>, "payload": { … }}`.

### Client → Server

| message type | payload | when |
|---|---|---|
| `chat` | `ChatPayload(message, session_id?)` | Always. `session_id` is required after onboarding completes; forbidden during onboarding. |

`ChatPayload` forbids extra fields (`ConfigDict(extra="forbid")`) and validates `message` length (1–5000 chars).

### Server → Client

| frame type | `payload` | meaning |
|---|---|---|
| `onboarding` | `OnboardingPayload` | Emitted once on the first validated message. Carries `session_id`, `employee_id`, the formatted prompt text, and the structured list of questions. |
| `onboarding_required` | `OnboardingRequiredPayload` | Emitted when the user gave some but not all answers. Lists answered keys, missing questions, and the remaining prompt text. |
| `onboarding_complete` | `OnboardingCompletePayload` | All questions answered. Includes `answer_id`, the full `answers` map, and `session_id`. |
| `token` | `TokenPayload(text)` | A streamed chunk of the AI response. |
| `end` | `EndPayload(text)` | Final assembled text of the AI turn. |
| `error` | `ErrorPayload(message)` | Non-fatal validation/dispatch error. Connection stays open. |

Errors are **recoverable**: the server never closes the socket on a protocol error. The client can resend a well-formed message.

---

## Onboarding Flow

1. **Fetch active questions** — `OnboardingQuestionRepository.get_active_questions()` selects all rows where `is_active = True`, ordered by `display_order`.
2. **Present** — Questions are formatted into a numbered block (`_format_questions`) and sent to the user. They also arrive as a structured `OnboardingPayload.questions` list so the front end can render a native form if desired.
3. **Extract** — On the next user message, `extract_and_validate_answers` sends the user's free-text reply to Gemini with an `ONBOARDING_EXTRACTION_PROMPT` that instructs the model to output a strict JSON object mapping `question_key → string | list[string]`. No additional context is used.
4. **Parse & merge** — The JSON is parsed defensively (stripping accidental code fences, dropping null/empty values). It is then merged with any previously collected answers (passed via `session_state["answers"]`).
5. **Validate completeness** — Every active question key is checked; answered keys are reported, missing keys are collected into `missing_questions`.
6. **Persist** — The merged answers are written to `onboarding_answers.answers` (JSONB), with `status` updated to `incomplete` or `complete`.
7. **Complete** — When complete, answers are flattened into a `company_details` row via `CompanyDetailRepository`.
8. **Follow-up** — If incomplete, a formatted "please answer the remaining questions" prompt is sent as `onboarding_required`.

The `answer_id` (UUID of the `onboarding_answers` row) is carried across turns in `session_state`, so the same row is updated each time.

---

## Chat Flow

Once `onboarding_pending` is `False` and `session_id` has been validated:

1. The user message is persisted via `ChatSessionService.add_user_message` (with an incrementing `sequence_number`).
2. `ChatService.astream` pipes the message through the LCEL chain (`SUPPORT_PROMPT | Gemini model`), yielding content chunks.
3. Each chunk is wrapped in a `token` WebSocket frame and sent immediately.
4. When streaming finishes, the assembled text is sent as an `end` frame.
5. The full assistant reply is persisted via `ChatSessionService.add_assistant_message`.

The synchronous HTTP endpoint (`POST /chat`) is a simpler alternative: it returns a single `ChatResponse(answer)` without streaming, history, or onboarding.

---

## RAG / Knowledge Base

A retrieval-augmented generation pipeline is scaffolded and ready:

- **Embeddings** — `GoogleGenerativeAIEmbeddings(model="gemini-embedding-001")`.
- **Vector store** — `PGVector` from `langchain_postgres`, using the same PostgreSQL database with the pgvector extension. Collection: `company_documents`.
- **Retriever** — `vector_store.as_retriever(search_kwargs={"k": 4})` returns the top 4 most similar document chunks.
- **RAG prompt** — `RAG_PROMPT` instructs the model to answer using only the retrieved context.

The RAG pipeline is not yet wired into the chat route; the components are available in `app/Infrastructure/rag/` for integration.

---

## Environment Configuration

Settings are loaded from a `.env` file via `pydantic-settings` (`app/core/config.py`).

| Setting | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | ✅ | — | Google AI (Gemini) API key |
| `DATABASE_URL` | ✅ | — | PostgreSQL connection string |
| `APP_NAME` | — | `Digital Twin API` | Application display name |
| `ENVIRONMENT` | — | `development` | Environment label |
| `MODEL_NAME` | — | `gemini-3.8-flash` | Gemini chat model name |
| `MODEL_TEMPERATURE` | — | `0.2` | LLM sampling temperature |

Example `.env`:

```
GEMINI_API_KEY=your-key-here
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/digital_twin
```

---

## Getting Started

### Prerequisites

- Python 3.12+
- Docker (for PostgreSQL + pgvector)

### Step 1 — Start the database

```bash
docker compose up -d
```

This starts a `pgvector/pgvector:pg17` container named `digital_twin_postgres` on port 5432, with a database `digital_twin` and credentials `postgres:postgres`.

### Step 2 — Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4 — Configure environment

Create a `.env` file in the project root (see [Environment Configuration](#environment-configuration)).

### Step 5 — Apply migrations & seed

```bash
alembic upgrade head
python -m scripts.init_db
```

`init_db` is idempotent: it applies migrations and seeds default onboarding questions only if the table is empty.

### Step 6 — Run the server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API is now available at `http://localhost:8000`. Interactive docs are at `http://localhost:8000/docs`.

---

## Database Migrations (Alembic)

Schema changes are managed by Alembic. The migration configuration lives in `alembic.ini`, the environment in `alembic/env.py` (wired to `app.core.config.get_settings()` and `app.database.base.Base.metadata`), and migration scripts in `alembic/versions/`.

Create a new migration:

```bash
alembic revision --autogenerate -m "describe the change"
```

Apply migrations:

```bash
alembic upgrade head
```

Roll back one migration:

```bash
alembic downgrade -1
```

All ORM models are imported in `alembic/env.py` so autogenerate detects them. Add new model imports there as the project grows.

---

## Seeding Onboarding Questions

Default onboarding questions are seeded by `scripts/init_db.py`. The seed set covers:

| Key | Question | Category |
|---|---|---|
| `company_name` | What is your company name? | company |
| `industry` | What industry does your company operate in? | company |
| `employee_count` | How many employees does your company have? | company |

…plus additional questions for operating countries, products/services, customers, departments, challenges/goals, and information types.

To re-seed (or add new questions), either edit the `DEFAULT_QUESTIONS` list in `scripts/init_db.py` or insert directly into the `onboarding_questions` table.

---

## Testing

A WebSocket integration test is in `tests/test_websocket.py`. It connects to a running server and exercises the chat protocol.

```bash
# Start the server first, then:
python -m tests.test_websocket
```

The test uses the `websockets` library to send a chat message, receive streamed token frames, and print the final assistant response.

---

## API Reference

### HTTP

| Method | Path | Description |
|---|---|---|
| `POST` | `/chat` | Send a message and receive a complete response. Body: `{"message": "…"}` (1–5000 chars). Response: `{"answer": "…"}`. |

### WebSocket

| Path | Description |
|---|---|
| `ws://…/ws/chat` | Bidirectional streaming chat. See [WebSocket Protocol](#websocket-protocol) for the full frame specification. |

### FastAPI docs

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## License

This project is internal and proprietary. No license is granted for external use.
