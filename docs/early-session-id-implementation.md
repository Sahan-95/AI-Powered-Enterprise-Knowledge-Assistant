# Early Session ID Issuance on First Message

## Overview

This document describes the change to **when the chat `session_id` is
issued**.  Previously the `session_id` was generated only after the user
answered **all** onboarding questions (i.e. when `status` became
`complete`).  Now the `session_id` is issued **as soon as the user's
first message is validated** against the `employee_ids` table, and it
must be echoed back by the client on **every** subsequent message —
including onboarding answers.

## Verification of the previous implementation

Before implementing, the existing flow was reviewed:

- `OnboardingService.extract_and_validate_answers()` generated
  `session_id = uuid.uuid4()` **only** when `is_complete` was `True`,
  then persisted it on the `onboarding_answers` row and returned it in
  `AnswerValidationResult.session_id`.
- `ws_chat.py` sent the `session_id` only inside the
  `onboarding_complete` frame and only validated it on post-onboarding
  chat messages.
- The `ChatSession` row was created only on onboarding completion.

So the requested scenario — "session id created on the first message
and required on every subsequent message" — was **not** implemented.
This change implements it.

## Goals

1. Issue a `session_id` (UUID) up-front, on the user's first validated
   message (the one containing the employee code).
2. Send the `session_id` to the client in the very first `onboarding`
   frame so the client can store it immediately.
3. Require the `session_id` on **every** subsequent message — both
   onboarding answers and post-onboarding chat.
4. Validate the `session_id` before processing any message after the
   first.
5. Create the `ChatSession` row up-front (on the first message) so the
   conversation history is captured from the start.
6. Link the `ChatSession` to the `onboarding_answers` row once
   onboarding completes.
7. Record the validated `employee_id` on the `onboarding_answers` row.

## New flow

```mermaid
sequenceDiagram
    participant Client
    participant WS as WebSocket (/ws/chat)
    participant EVS as EmployeeValidationService
    participant OBS as OnboardingService
    participant CSS as ChatSessionService
    participant DB as Database

    Note over Client,WS: 1. First message (employee code)
    Client->>WS: {"type":"chat","payload":{"message":"DT/EMP/000010"}}
    WS->>EVS: validate_message("DT/EMP/000010")
    EVS-->>WS: is_valid=True, employee_id="DT/EMP/000010"
    WS->>WS: session_id = uuid4()
    WS->>OBS: start_onboarding(session_id, employee_id)
    OBS->>DB: INSERT onboarding_answers (session_id, employee_id)
    WS->>CSS: create_session(session_id, employee_id, first_message)
    CSS->>DB: INSERT chat_sessions + first user message
    WS->>CSS: add_assistant_message(confirmation + questions)
    CSS->>DB: INSERT chat_messages (role=assistant)
    WS-->>Client: token (confirmation) + onboarding frame (session_id)

    Note over Client,WS: 2. Onboarding answers (with session_id)
    Client->>WS: {"type":"chat","payload":{"message":"...answers...","session_id":"<uuid>"}}
    WS->>WS: _validate_session_id(payload)
    WS->>CSS: add_user_message(message)
    WS->>OBS: extract_and_validate_answers(...)
    OBS->>DB: UPDATE onboarding_answers (answers, status)
    alt incomplete
        WS->>CSS: add_assistant_message(follow_up_text)
        WS-->>Client: onboarding_required (session_id)
    else complete
        WS->>CSS: add_assistant_message(thank_you_text)
        WS-->>Client: onboarding_complete (session_id)
    end

    Note over Client,WS: 3. Post-onboarding chat (with session_id)
    Client->>WS: {"type":"chat","payload":{"message":"...","session_id":"<uuid>"}}
    WS->>WS: _validate_session_id(payload)
    WS->>WS: handle_chat(...) → AI streaming
    WS->>CSS: add_user_message / add_assistant_message
    WS-->>Client: token frames + end frame
```

## Relationship between tables

The `chat_sessions.onboarding_answer_id` column has been **removed**.
Because the chat session is now created **before** onboarding answers are
collected, the relationship is reversed:

```
chat_sessions.id  ←──  onboarding_answers.session_id
chat_sessions.id  ←──  chat_messages.session_id
```

The `onboarding_answers` table keeps its `session_id` column (pointing
to `chat_sessions.id`) and its `employee_id` column (the validated
employee code).  The `chat_sessions` table now stores `employee_id`
directly instead of an `onboarding_answer_id` FK.

## Files changed

| File | Change |
|------|--------|
| `app/domain/models/chat_session.py` | Removed `onboarding_answer_id` FK column; added `employee_id` column. |
| `alembic/versions/2026_10_05_1416-291054a402b1_drop_onboarding_answer_id_and_add_.py` | **New** migration dropping the FK and adding `employee_id`. |
| `app/Infrastructure/databases/repositories/chat_session_repository.py` | `create()` takes `employee_id` instead of `onboarding_answer_id`; removed `update_onboarding_answer_id()`. |
| `app/services/chat_session_service.py` | `create_session()` takes `employee_id`; removed `link_onboarding_answer()`. |
| `app/domain/models/onboarding_answer.py` | Added nullable `employee_id` column. |
| `alembic/versions/2026_10_05_1336-31509f46e38a_add_employee_id_to_onboarding_answers.py` | **New** migration adding the column. |
| `app/Infrastructure/databases/repositories/onboarding_answer_repository.py` | Added `create_with_session()` and `get_by_session_id()`. |
| `app/services/onboarding_service.py` | Added `start_onboarding()`; removed late `session_id` generation from `extract_and_validate_answers()` (now looks it up from the existing row). |
| `app/schemas/ws.py` | Added `session_id` (+ optional `employee_id`) to `OnboardingPayload`; added `session_id` to `OnboardingRequiredPayload`. |
| `app/api/routes/chats/ws_chat.py` | Issue `session_id` on first message; create `ChatSession` up-front with `employee_id`; persist **all** messages (first message, confirmation, onboarding answers, follow-ups, post-onboarding chat); validate `session_id` on every subsequent message. |

## Step-by-step

### Step 1 — Model: `employee_id` column

`app/domain/models/onboarding_answer.py`

```python
employee_id: Mapped[Optional[str]] = mapped_column(
    String(20),
    nullable=True,
    default=None,
)
```

Records the validated employee code supplied on the first message.

### Step 2 — Migration

`alembic/versions/2026_10_05_1336-31509f46e38a_add_employee_id_to_onboarding_answers.py`

- `down_revision` = `f4ef59e32f91` (the employee_ids seed migration).
- `upgrade()` adds the nullable `employee_id` column.
- `downgrade()` drops it.
- Existing rows are left `NULL`.

Run:

```bash
alembic upgrade head
```

### Step 3 — Repository: `create_with_session` / `get_by_session_id`

`app/Infrastructure/databases/repositories/onboarding_answer_repository.py`

- `create_with_session(session_id, employee_id)` — inserts an
  `onboarding_answers` row pre-populated with the session id and the
  validated employee id.  Called on the first validated message.
- `get_by_session_id(session_id)` — look up an onboarding answer by
  session id (for future use).

### Step 4 — Service: `start_onboarding`

`app/services/onboarding_service.py`

New method:

```python
def start_onboarding(self, session_id, employee_id) -> uuid.UUID:
    row = self._answer_repository.create_with_session(
        session_id=session_id,
        employee_id=employee_id,
    )
    self._answer_repository.commit()
    return row.id
```

`extract_and_validate_answers()` no longer generates a `session_id`.
Instead it looks up the existing `session_id` from the answer row (which
was set on the first message) and returns it in
`AnswerValidationResult.session_id` so the route can echo it on every
onboarding frame.

### Step 5 — Schemas: `session_id` in onboarding frames

`app/schemas/ws.py`

- `OnboardingPayload.session_id` (required `str`) and
  `OnboardingPayload.employee_id` (optional `str`).
- `OnboardingRequiredPayload.session_id` (optional `str`).

The `onboarding_complete` frame already carried `session_id`; it now
always echoes the up-front issued id.

### Step 6 — ChatSession model: drop FK, add employee_id

Because the `ChatSession` is now created **before** onboarding answers
are collected, the `onboarding_answer_id` foreign key is no longer
needed.  The relationship is reversed: `onboarding_answers.session_id`
points back to `chat_sessions.id`.

- `ChatSession` model: removed `onboarding_answer_id` FK column, added
  `employee_id` column.
- `ChatSessionRepository.create()` takes `employee_id` instead of
  `onboarding_answer_id`.
- `ChatSessionService.create_session()` takes `employee_id`.
- Removed `update_onboarding_answer_id()` / `link_onboarding_answer()`.
- Migration `2026_10_05_1416` drops the FK + column and adds
  `employee_id`.

### Step 7 — WebSocket route: persist all messages

`app/api/routes/chats/ws_chat.py`

`_handle_first_valid_message` now:

1. Generates `session_id = uuid.uuid4()`.
2. Calls `onboarding.start_onboarding(session_id, employee_id)` to
   create the `onboarding_answers` row up-front.
3. Calls `chat_session_service.create_session(session_id, employee_id,
   first_message)` to create the `chat_sessions` row up-front.  The
   first user message is persisted inside `create_session`.
4. Emits the confirmation + `onboarding` frame **with `session_id`**.
5. **Persists the assistant's confirmation + onboarding questions** as
   an assistant message so the history includes the first assistant
   response.

`handle_onboarding_answer` now persists **every** turn:
- the user's onboarding-answer message (role=`user`)
- the assistant's follow-up text or thank-you text (role=`assistant`)

`handle_chat` persists the user message and the streamed AI reply, as
before.

The main loop validates `session_id` on **every** message after the
first (both onboarding answers and post-onboarding chat).  The first
message is the only one that does not require a `session_id`.

### Message persistence summary

| Turn | User message persisted | Assistant message persisted |
|------|------------------------|-----------------------------|
| 1st message (employee code) | Yes (in `create_session`) | Yes (confirmation + onboarding questions) |
| Onboarding answer (incomplete) | Yes | Yes (follow-up text) |
| Onboarding answer (complete) | Yes | Yes (thank-you text) |
| Post-onboarding chat | Yes | Yes (streamed AI reply) |

## WebSocket protocol examples

### First message (client → server)

```json
{"type":"chat","payload":{"message":"Hi, my code is DT/EMP/000010"}}
```

### First response (server → client)

```json
{"type":"token","payload":{"text":"Your employee code DT/EMP/000010 has been verified..."}}
{"type":"onboarding","payload":{"prompt_text":"...","questions":[...],"session_id":"f47ac10b-58cc-4372-a567-0e02b2c3d479","employee_id":"DT/EMP/000010"}}
{"type":"end","payload":{"text":"..."}}
```

### Onboarding answer (client → server) — session_id required

```json
{"type":"chat","payload":{"message":"My company is Acme...","session_id":"f47ac10b-58cc-4372-a567-0e02b2c3d479"}}
```

### Onboarding required (server → client) — session_id echoed

```json
{"type":"onboarding_required","payload":{"prompt_text":"...","answered_keys":[...],"missing_questions":[...],"answer_id":"...","session_id":"f47ac10b-58cc-4372-a567-0e02b2c3d479","is_complete":false}}
```

### Post-onboarding chat (client → server) — session_id required

```json
{"type":"chat","payload":{"message":"What can you tell me?","session_id":"f47ac10b-58cc-4372-a567-0e02b2c3d479"}}
```

## Validation rules

| Message # | `session_id` required? | Validated? |
|-----------|------------------------|------------|
| 1 (first message, employee code) | No | Employee id validated against `employee_ids` |
| 2..N (onboarding answers) | Yes | `_validate_session_id` |
| 2..N (post-onboarding chat) | Yes | `_validate_session_id` |

## Testing checklist (Todo)

- [x] Migration adds `employee_id` to `onboarding_answers` and applies cleanly.
- [x] Migration drops `onboarding_answer_id` and adds `employee_id` to
      `chat_sessions` and applies cleanly.
- [x] All modules compile and the app imports without error.
- [ ] Connect via WebSocket, send `DT/EMP/000010` → first response
      includes `session_id` in the `onboarding` frame.
- [ ] Verify `chat_sessions.employee_id` is populated with
      `DT/EMP/000010` after the first message.
- [ ] Verify `chat_sessions.onboarding_answer_id` column no longer
      exists.
- [ ] Verify `chat_messages` contains the first user message **and** the
      first assistant confirmation after the first message.
- [ ] Send an onboarding answer **without** `session_id` → `error` frame
      "session_id is required...".
- [ ] Send an onboarding answer **with** the issued `session_id` →
      `onboarding_required` (or `onboarding_complete`) frame echoes the
      same `session_id`.
- [ ] Verify `chat_messages` contains the onboarding-answer user message
      **and** the assistant follow-up after each onboarding turn.
- [ ] Send an onboarding answer with a **wrong** `session_id` → `error`
      frame "session_id does not match...".
- [ ] Complete onboarding → `onboarding_complete` echoes the same
      `session_id`.
- [ ] Post-onboarding chat without `session_id` → `error` frame.
- [ ] Post-onboarding chat with valid `session_id` → AI reply streamed
      and persisted to `chat_messages` (user + assistant).
- [ ] Verify `onboarding_answers.session_id` matches the
      `chat_sessions.id` issued on the first message.
- [ ] Verify `onboarding_answers.employee_id` is populated with
      `DT/EMP/000010`.
- [ ] Verify `chat_sessions.first_message` stores the user's first
      message.

## Future improvements

- Add an index on `onboarding_answers.session_id` for faster lookups.
- Persist the `employee_id` on the `chat_sessions` row as well, if a
  per-session employee view is needed (already done in this revision).
- Add a dedicated `session_started` frame type if the client wants to
  distinguish "session issued" from "onboarding questions".
- Consider invalidating a `session_id` after a period of inactivity.

## Revision history

- **2026-10-05 (v2)** — Removed `chat_sessions.onboarding_answer_id` FK
  column (the session is created before onboarding answers, so the
  relationship is reversed via `onboarding_answers.session_id`).  Added
  `chat_sessions.employee_id` column.  Now persists **all** messages to
  `chat_messages` — the first user message, the first assistant
  confirmation, every onboarding-answer user message, every assistant
  follow-up / thank-you, and every post-onboarding chat turn.
- **2026-10-05 (v1)** — Initial implementation of early `session_id`
  issuance on the first validated message.  `session_id` is now required
  and validated on every subsequent message (onboarding answers and
  post-onboarding chat).  `ChatSession` is created up-front and linked
  to the `onboarding_answers` row on completion.
