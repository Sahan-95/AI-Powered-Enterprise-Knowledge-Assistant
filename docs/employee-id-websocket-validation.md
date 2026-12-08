# Employee ID Validation in WebSocket Chat

## Overview

This document describes the implementation that validates the user's first
WebSocket chat message for an employee identifier before the onboarding
flow begins.

Previously, the first user message (e.g. "hi", "who are you", "how can you
help me today") was sent straight to the AI and the onboarding questions
were appended to the assistant reply.  Now the server first checks whether
the message contains a known, active employee code in the format
`DT/EMP/000001`.  Only valid codes are allowed to proceed to onboarding.

## Goals

- Gate the onboarding flow behind a valid employee identifier.
- Reject unknown or inactive employee codes with a clear assistant reply.
- Keep the existing onboarding and chat-session behaviour unchanged once
  validation passes.
- Follow the project's layered architecture (model → repository → service →
  route).

## Behaviour

### First message scenarios

| Scenario | Server response |
|---|---|
| Message contains a known, active employee id (e.g. `DT/EMP/000001`) | Fixed confirmation message + onboarding questions. The message is NOT forwarded to the AI. |
| Message contains no employee id | Assistant replies: "Please enter your employee code (e.g. DT/EMP/000001) to continue." |
| Message contains a code not in the database (e.g. `DT/EMP/999999`, `DT/EMP/99`) | Assistant replies: "This code is not in our records. Please enter the correct employee code." |

> Important: The user's first message is never sent to the LLM.  The AI
> has no knowledge of employee records, so forwarding the raw message
> produced irrelevant responses such as "I do not have access to the
> information regarding the reference code...".  The server now emits a
> fixed confirmation for valid codes and a fixed rejection for invalid
> ones, then proceeds directly to onboarding.

### WebSocket frame flow (valid code)

1. Client connects to `/ws/chat`.
2. Client sends `{"type":"chat","payload":{"message":"Hi, I am DT/EMP/000001"}}`.
3. Server extracts `DT/EMP/000001`, confirms it exists and is active.
4. Server sends a `token` frame: "Your employee code DT/EMP/000001 has been
   verified. Before we continue, please answer the following onboarding
   questions so I can assist you better."
5. Server sends an `onboarding` frame with the active questions.
6. Server sends the final `end` frame containing the confirmation +
   onboarding prompt text.
7. Subsequent messages from the client are treated as onboarding answers
   until all questions are answered.

### WebSocket frame flow (invalid / missing code)

1. Client connects to `/ws/chat`.
2. Client sends `{"type":"chat","payload":{"message":"Hello"}}`.
3. Server cannot find an employee id.
4. Server sends a single `token` frame: "Please enter your employee code
   (e.g. DT/EMP/000001) to continue."
5. Server sends an `end` frame with the same text.
6. The client may retry with a new message containing a valid code.
   Onboarding is never triggered for invalid codes.

## Files changed

### New files

- [app/domain/models/employee_id.py](app/domain/models/employee_id.py)  
  SQLAlchemy reference model for `employee_ids`.
- [app/Infrastructure/databases/repositories/employee_id_repository.py](app/Infrastructure/databases/repositories/employee_id_repository.py)  
  Repository with `get_by_employee_id()` and `is_active_employee()`.
- [app/services/employee_validation_service.py](app/services/employee_validation_service.py)  
  Service that extracts and validates employee ids from free text.
- [alembic/versions/2026_10_05_0959-f4ef59e32f91_create_employee_ids_table_with_seed_data.py](alembic/versions/2026_10_05_0959-f4ef59e32f91_create_employee_ids_table_with_seed_data.py)  
  Alembic migration that creates the table and seeds
  `DT/EMP/000001`..`DT/EMP/000010`.

### Modified files

- [app/api/routes/chats/ws_chat.py](app/api/routes/chats/ws_chat.py)  
  Added first-message employee validation before onboarding.
- [alembic/env.py](alembic/env.py)  
  Imported `EmployeeId` so autogenerate detects the table.

## Implementation details

### Employee id format

The accepted format is a case-insensitive regular expression:

```text
\bDT/EMP/\d{6}\b
```

Examples: `DT/EMP/000001`, `dt/emp/000010`.

### Validation service

`EmployeeValidationService.validate_message(message)` returns an
`EmployeeValidationResult` with:

- `is_valid` — `True` only when the id exists and is active.
- `employee_id` — the normalized uppercase id, or `None`.
- `message` — user-facing text when invalid.

The service is instantiated in the WebSocket route and uses the existing
`SessionLocal` synchronous session, consistent with
`ChatSessionService` and `OnboardingService`.

### WebSocket route changes

Two helpers were added to [ws_chat.py](app/api/routes/chats/ws_chat.py):

- `_emit_employee_required(...)` — emits the `token` + `end` frames for an
  invalid/missing code.
- `_handle_first_valid_message(...)` — emits the confirmation message and
  the onboarding questions for a valid code.  Replaces the previous flow
  that forwarded the raw first message to the AI.

The main loop now validates the employee id **before** storing
`first_message` or invoking the AI:

1. When `session_state["first_message"]` is `None`, the message is
   validated against the `employee_ids` table.
2. If invalid, the assistant rejection is emitted and the loop waits for
   another message.  `first_message` is not set, so the next message is
   still treated as the first message.
3. If valid, `employee_id` and `first_message` are stored, the
   confirmation + onboarding questions are emitted, and onboarding is
   marked pending.  The AI is never called for the first message.

If validation fails, the connection stays open and the user can retry.

## Migration status

The migration has been applied to the local database and the seed data was
verified:

```text
DT/EMP/000001 active
DT/EMP/000002 active
...
DT/EMP/000010 active
```

## Testing checklist

- [x] Migration runs and seeds 10 active employee ids.
- [x] `EmployeeValidationService` returns valid for `DT/EMP/000001`.
- [x] `EmployeeValidationService` returns invalid for missing id.
- [x] `EmployeeValidationService` returns invalid for unknown id
      (`DT/EMP/999999`).
- [x] `EmployeeValidationService` returns invalid for malformed id
      (`DT/EMP/99`).
- [x] Valid code does not forward the raw message to the AI.
- [ ] Connect via WebSocket and send a valid id → confirmation +
      onboarding appears, no AI "I do not have access..." response.
- [ ] Connect via WebSocket and send `DT/EMP/99` → "This code is not in
      our records. Please enter the correct employee code."  No
      onboarding questions.
- [ ] Connect via WebSocket and send `DT/EMP/999999` → same rejection
      as above.
- [ ] Connect via WebSocket and send no id → "Please enter your
      employee code..."
- [ ] Complete onboarding and confirm chat session is created as before.

## Future improvements

- Add a dedicated WebSocket frame type (e.g. `employee_required`) if the
  client wants to render a special UI for the employee-code prompt.
- Support fuzzy matching or multiple id formats if business rules change.
- Add rate limiting or lockout after repeated invalid attempts.

## Revision history

- **2026-10-05 (v2)** — Fixed issue where the first message was forwarded
  to the AI even for valid codes, producing irrelevant responses such as
  "I do not have access to the information regarding the reference code...".
  The first message is now never sent to the LLM; a fixed confirmation is
  emitted for valid codes and a fixed rejection for invalid ones.  Also
  fixed the rejection message for unknown codes and ensured malformed ids
  like `DT/EMP/99` are treated as missing (the regex requires six digits).
- **2026-10-05 (v1)** — Initial implementation of employee-id validation
  on the first WebSocket message.
