# Chat Session & Message Storage Implementation

## Overview

This document describes the implementation of **chat session and message
persistence** so that the full conversation history (user questions + AI
assistant answers) can be stored, retrieved, and displayed later in a
"recent chats" view.

### Goals

1. When onboarding completes and the server issues a `session_id`, create a
   `ChatSession` row keyed by that `session_id`.
2. Store the **user's first message** separately on the session row (for
   preview rendering in a recent-chats list) **and** as the first message
   in the messages table.
3. Persist every subsequent **user message** and **assistant message** as
   ordered rows in a `ChatMessages` table.
4. Do **not** alter existing tables — the new tables are additive only.
5. Use Alembic for the migration and follow the existing repository /
   service / route architecture.

---

## Data Model

```mermaid
erDiagram
    onboarding_answers ||--o| chat_sessions : "onboarding_answer_id"
    chat_sessions ||--o{ chat_messages : "session_id"

    onboarding_answers {
        uuid id PK
        jsonb answers
        string status
        uuid session_id
    }

    chat_sessions {
        uuid id PK "same as session_id"
        uuid onboarding_answer_id FK
        text first_message "user's 1st msg, for preview"
        string title
        timestamp created_at
        timestamp updated_at
    }

    chat_messages {
        uuid id PK
        uuid session_id FK
        string role "user | assistant"
        text content
        int sequence_number
        timestamp created_at
    }
```

### Key design decisions

| Decision | Rationale |
|----------|-----------|
| `chat_sessions.id` = the `session_id` issued during onboarding | Avoids a separate mapping; the client already knows the id. |
| `first_message` stored on the session row | A recent-chats preview can be rendered with a single-row read — no join to messages. |
| `sequence_number` on each message | Deterministic ordering without relying on timestamp precision. |
| `onboarding_answer_id` FK with `ON DELETE SET NULL` | Keeps the chat session even if the onboarding row is deleted. |
| `session_id` FK on messages with `ON DELETE CASCADE` | Deleting a session cleans up its messages. |
| Composite index `(session_id, sequence_number)` | Optimises the most common query: "all messages for a session, ordered". |

---

## Files Created / Changed

| File | Change |
|------|--------|
| `app/domain/models/chat_session.py` | **New** — `ChatSession` ORM model. |
| `app/domain/models/chat_message.py` | **New** — `ChatMessage` ORM model. |
| `alembic/versions/2026_10_02_1100-b2c3d4e5f6a7_create_chat_sessions_and_chat_messages.py` | **New** — migration creating both tables + index. |
| `alembic/env.py` | Registered the two new models for autogenerate. |
| `app/Infrastructure/databases/repositories/chat_session_repository.py` | **New** — `ChatSessionRepository`. |
| `app/Infrastructure/databases/repositories/chat_message_repository.py` | **New** — `ChatMessageRepository`. |
| `app/services/chat_session_service.py` | **New** — `ChatSessionService` orchestrator. |
| `app/api/routes/chats/ws_chat.py` | Create session on onboarding completion; persist user + assistant messages on every chat turn. |

---

## Step-by-Step Guide

### Step 1 — Domain models

#### `app/domain/models/chat_session.py`

`ChatSession` represents one conversation. Its `id` is the same UUID that
was issued as `session_id` during onboarding.  The `first_message` column
stores the user's very first chat message (the one that triggered the
onboarding flow) so a preview can be rendered without joining to messages.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | = `session_id` from onboarding. |
| `onboarding_answer_id` | UUID FK → `onboarding_answers.id` | Nullable, `ON DELETE SET NULL`. |
| `first_message` | Text | User's first message, for preview. |
| `title` | String(300) | Derived from `first_message` (truncated). |
| `created_at` / `updated_at` | Timestamp | Server defaults. |

#### `app/domain/models/chat_message.py`

`ChatMessage` represents a single message — either `"user"` or
`"assistant"`.  Ordered by `sequence_number` within a session.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | Generated via `uuid4`. |
| `session_id` | UUID FK → `chat_sessions.id` | `ON DELETE CASCADE`. |
| `role` | String(20) | `"user"` or `"assistant"`. |
| `content` | Text | Full message text. |
| `sequence_number` | Integer | 1-based, auto-computed by the repository. |
| `created_at` | Timestamp | Server default. |

### Step 2 — Alembic migration

`alembic/versions/2026_10_02_1100-b2c3d4e5f6a7_create_chat_sessions_and_chat_messages.py`

- `down_revision` = `a1b2c3d4e5f6` (the session-id migration from the
  previous feature).
- Creates `chat_sessions` then `chat_messages` (order matters for the FK).
- Creates a composite index
  `ix_chat_messages_session_id_sequence_number` on
  `(session_id, sequence_number)`.
- **No existing table is altered** — the migration is purely additive.
- **No backfill is needed** — there is no prior chat history to migrate.

Run:

```bash
alembic upgrade head
```

### Step 3 — Repositories

#### `ChatSessionRepository`

| Method | Purpose |
|--------|---------|
| `create(session_id, onboarding_answer_id, first_message, title)` | Insert a new session row. |
| `get_by_id(session_id)` | Fetch a session by id. |
| `update_title(session_id, title)` | Update the title. |
| `commit()` | Commit the transaction. |

#### `ChatMessageRepository`

| Method | Purpose |
|--------|---------|
| `add_message(session_id, role, content)` | Append a message; `sequence_number` is auto-computed as `max(existing) + 1`. |
| `get_by_session(session_id)` | All messages, ordered by sequence. |
| `get_recent(session_id, limit)` | Most recent `limit` messages (oldest-first). |
| `commit()` | Commit the transaction. |

### Step 4 — Service

`app/services/chat_session_service.py`

`ChatSessionService` follows the same dependency-injection pattern as
`OnboardingService`: repositories can be injected for testing, or the
service creates its own `SessionLocal` and owns the lifecycle.

| Method | Purpose |
|--------|---------|
| `create_session(session_id, onboarding_answer_id, first_message)` | Create the session row + persist the first user message. |
| `add_user_message(session_id, content)` | Persist a user message. |
| `add_assistant_message(session_id, content)` | Persist an assistant message. |
| `get_session(session_id)` | Fetch the session row. |
| `get_messages(session_id)` | Full history (chronological). |
| `get_recent_messages(session_id, limit)` | Recent history (chronological). |

The title is auto-derived from `first_message` (truncated to 80 chars).

### Step 5 — WebSocket integration

`app/api/routes/chats/ws_chat.py`

1. **`chat_websocket`** instantiates `ChatSessionService` and tracks
   `first_message` in `session_state`.
2. **`handle_onboarding_answer`** — when onboarding completes, calls
   `chat_session_service.create_session(...)` with the issued
   `session_id`, the `onboarding_answer_id`, and the captured
   `first_message`.
3. **`handle_chat`** — after streaming completes, persists both the user
   message and the assembled assistant reply via
   `add_user_message()` / `add_assistant_message()`.

---

## Data Flow

```mermaid
sequenceDiagram
    participant Client
    participant WS as WebSocket
    participant CSS as ChatSessionService
    participant DB

    Note over Client,WS: Onboarding completes
    WS->>CSS: create_session(session_id, answer_id, first_message)
    CSS->>DB: INSERT chat_sessions(...)
    CSS->>DB: INSERT chat_messages(role="user", seq=1)
    WS-->>Client: onboarding_complete { session_id }

    Note over Client,WS: Normal chat turn
    Client->>WS: { message, session_id }
    WS->>WS: validate session_id
    WS->>WS: stream AI response (token frames)
    WS->>CSS: add_user_message(session_id, message)
    WS->>CSS: add_assistant_message(session_id, final_text)
    CSS->>DB: INSERT chat_messages(role="user", seq=N)
    CSS->>DB: INSERT chat_messages(role="assistant", seq=N+1)
    WS-->>Client: end frame
```

---

## Future: Retrieving Chat History

The service already exposes the methods needed:

```python
# Full history
messages = chat_session_service.get_messages(session_id)

# Recent N messages (for context window)
recent = chat_session_service.get_recent_messages(session_id, limit=50)

# Session preview (first message + title)
session = chat_session_service.get_session(session_id)
```

A future REST endpoint (e.g. `GET /api/sessions/{session_id}/messages`)
can wrap these calls.

---

## Running the Migration

```bash
# Apply
alembic upgrade head

# Rollback
alembic downgrade -1
```

---

## TODO Checklist

| # | Task | Description | Status |
|---|------|-------------|--------|
| 1 | Create `ChatSession` model | ORM model with `id`, `onboarding_answer_id` FK, `first_message`, `title`, timestamps. | ✅ Done |
| 2 | Create `ChatMessage` model | ORM model with `session_id` FK, `role`, `content`, `sequence_number`, `created_at`. | ✅ Done |
| 3 | Create Alembic migration | `create chat_sessions and chat_messages tables`; composite index on `(session_id, sequence_number)`. No existing tables altered. | ✅ Done |
| 4 | Register models in `alembic/env.py` | Import `ChatSession` and `ChatMessage` so autogenerate detects them. | ✅ Done |
| 5 | Create `ChatSessionRepository` | `create`, `get_by_id`, `update_title`, `commit`. | ✅ Done |
| 6 | Create `ChatMessageRepository` | `add_message` (auto sequence), `get_by_session`, `get_recent`, `commit`. | ✅ Done |
| 7 | Create `ChatSessionService` | Orchestrates session creation + message persistence; DI-friendly. | ✅ Done |
| 8 | Wire into `ws_chat.py` | Create session on onboarding completion; persist user + assistant messages on every chat turn. | ✅ Done |
| 9 | Run migration | `alembic upgrade head` against the database. | ☐ Pending |
| 10 | Add tests | Cover: session creation, message ordering, recent retrieval, missing session. | ☐ Pending |
| 11 | Add REST endpoint (future) | `GET /api/sessions/{session_id}/messages` to expose chat history to the client. | ☐ Future |
| 12 | Add recent-sessions endpoint (future) | `GET /api/sessions/recent` listing sessions with `first_message` preview. | ☐ Future |
