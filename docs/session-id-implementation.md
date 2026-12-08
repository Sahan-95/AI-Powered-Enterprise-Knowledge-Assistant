# Session ID Implementation for WebSocket Chat

## Overview

This document describes the implementation of a **chat session id** that is
issued by the server once a user completes onboarding, and must be echoed
back by the client on every subsequent chat message so the server can
validate that the message belongs to the same session.

### Goals

1. When onboarding completes, the server generates a `session_id` (UUID),
   persists it on the `onboarding_answers` row, and sends it to the client
   inside the `onboarding_complete` frame.
2. The client must include this `session_id` in every subsequent `chat`
   message payload.
3. The server validates that:
   - a `session_id` is present after onboarding,
   - it is a valid UUID,
   - it matches the session id stored for the current WebSocket
     connection.
4. Existing data in the `onboarding_answers` table is backfilled with a
   default UUID per row via the Alembic migration.

---

## Architecture / Data Flow

```mermaid
sequenceDiagram
    participant Client
    participant WS as WebSocket (/ws/chat)
    participant OBS as OnboardingService
    participant DB as onboarding_answers

    Note over Client,WS: Onboarding phase
    Client->>WS: {"type":"chat","payload":{"message":"..."}}
    WS->>OBS: extract_and_validate_answers(...)
    OBS->>DB: update_answers(status="complete")
    OBS->>DB: update_session_id(session_id=uuid4)
    OBS-->>WS: AnswerValidationResult(session_id=...)
    WS-->>Client: {"type":"onboarding_complete","payload":{"answer_id":"...","answers":{...},"session_id":"..."}}

    Note over Client,WS: Chat phase (post-onboarding)
    Client->>WS: {"type":"chat","payload":{"message":"...","session_id":"<uuid>"}}
    WS->>WS: _validate_session_id(payload, session_state)
    alt valid
        WS->>WS: handle_chat(...)
        WS-->>Client: token / end frames
    else invalid / missing
        WS-->>Client: {"type":"error","payload":{"message":"..."}}
    end
```

---

## Files Changed

| File | Change |
|------|--------|
| `app/domain/models/onboarding_answer.py` | Added nullable `session_id` UUID column. |
| `alembic/versions/2026_10_02_1000-a1b2c3d4e5f6_add_session_id_to_onboarding_answers.py` | New migration: add column + backfill existing rows. |
| `app/Infrastructure/databases/repositories/onboarding_answer_repository.py` | Added `update_session_id()` and `get_session_id()` methods. |
| `app/services/onboarding_service.py` | Generate `session_id` on completion; added to `AnswerValidationResult`. |
| `app/schemas/ws.py` | Added `session_id` to `ChatPayload` (optional) and `OnboardingCompletePayload` (required). |
| `app/api/routes/chats/ws_chat.py` | Emit `session_id` in `onboarding_complete`; validate on every post-onboarding chat message. |

---

## Step-by-Step Guide

### Step 1 — Model: add `session_id` column

`app/domain/models/onboarding_answer.py`

A new nullable `UUID` column `session_id` is added to the
`OnboardingAnswer` model.  It is `NULL` while onboarding is incomplete and
populated with a freshly generated `uuid4` once the status becomes
`complete`.

```python
session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
    UUID(as_uuid=True),
    nullable=True,
    default=None,
)
```

### Step 2 — Migration: add column + backfill

`alembic/versions/2026_10_02_1000-a1b2c3d4e5f6_add_session_id_to_onboarding_answers.py`

- `down_revision` points to `650fc1d234cb` (the latest existing revision).
- `upgrade()` adds the nullable column, then runs an `UPDATE` that sets
  `session_id = gen_random_uuid()` for every existing row so all
  previously completed onboarding records have a non-null session id.
- `downgrade()` drops the column.

Run the migration:

```bash
alembic upgrade head
```

### Step 3 — Repository: `update_session_id` / `get_session_id`

`app/Infrastructure/databases/repositories/onboarding_answer_repository.py`

Two new methods:

- `update_session_id(answer_id, session_id)` — sets the column and flushes.
- `get_session_id(answer_id)` — returns the stored value or `None`.

### Step 4 — Service: generate & persist `session_id`

`app/services/onboarding_service.py`

- `AnswerValidationResult` gains a `session_id` field.
- Inside `extract_and_validate_answers`, when `is_complete` is `True`, a
  new `uuid4` is generated and persisted via
  `update_session_id()` **before** the commit, so a single transaction
  covers both the status update and the session id assignment.

### Step 5 — Schemas: expose `session_id`

`app/schemas/ws.py`

- `ChatPayload.session_id` — optional `str`; required by the server after
  onboarding completes.
- `OnboardingCompletePayload.session_id` — required `str`; issued by the
  server.

### Step 6 — WebSocket handler: emit & validate

`app/api/routes/chats/ws_chat.py`

- `session_state` now tracks `session_id`.
- On `onboarding_complete`, the issued `session_id` is stored in
  `session_state` and sent to the client.
- `_validate_session_id()` is called before `handle_chat()` for every
  post-onboarding message.  It enforces:
  1. presence of `session_id`,
  2. valid UUID format,
  3. equality with the stored value.
- On failure an `error` frame is sent and the connection stays open so the
  client can retry.

---

## WebSocket Protocol Examples

### Onboarding complete (server → client)

```json
{
  "type": "onboarding_complete",
  "payload": {
    "answer_id": "5df66fe2-3ba9-4ff3-b522-1019fc5b7139",
    "answers": { "...": "..." },
    "session_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
  }
}
```

### Subsequent chat message (client → server)

```json
{
  "type": "chat",
  "payload": {
    "message": "What can you tell me about my company?",
    "session_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
  }
}
```

### Validation error (server → client)

```json
{
  "type": "error",
  "payload": {
    "message": "session_id does not match the active chat session."
  }
}
```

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
| 1 | Add `session_id` to `OnboardingAnswer` model | New nullable UUID column; documented in docstring. | ✅ Done |
| 2 | Create Alembic migration | `add session_id to onboarding_answers`; backfills existing rows with `gen_random_uuid()`. | ✅ Done |
| 3 | Update `OnboardingAnswerRepository` | Add `update_session_id()` and `get_session_id()` methods. | ✅ Done |
| 4 | Update `OnboardingService` | Generate `uuid4` on completion; persist via repository; return in `AnswerValidationResult`. | ✅ Done |
| 5 | Update WS schemas | Add `session_id` to `ChatPayload` (optional) and `OnboardingCompletePayload` (required). | ✅ Done |
| 6 | Update `ws_chat.py` | Emit `session_id` in `onboarding_complete`; validate on every post-onboarding chat message. | ✅ Done |
| 7 | Run migration | `alembic upgrade head` against the database. | ☐ Pending |
| 8 | Update Bruno collection | Add `session_id` to post-onboarding chat requests in `Chat WebSocket.bru`. | ☐ Pending |
| 9 | Client integration | Client stores `session_id` from `onboarding_complete` and sends it on every subsequent message. | ☐ Pending |
| 10 | Add tests | Cover: missing session id, invalid UUID, mismatched UUID, valid flow. | ☐ Pending |
