# Onboarding Questions Feature

> Status: **Implemented (core)** — follow-up TODOs below.

## Overview

When a user sends their **first message** to the chat assistant over the
WebSocket endpoint (`ws://<host>/ws/chat`), the assistant now fetches a set of
**onboarding questions** from a reference table in the Digital Twin database,
appends them to its response, and asks the user to answer them before the
conversation can continue.

Example flow:

1. Client connects to `/ws/chat`.
2. Client sends:
   ```json
   {
     "type": "chat",
     "payload": { "message": "Hello, who are you?" }
   }
   ```
3. Server streams the AI answer as `token` frames, then:
   - emits a new **`onboarding`** frame containing the structured question list,
   - emits the final **`end`** frame whose `text` includes the AI answer **plus**
     the formatted onboarding questions block.
4. On every subsequent message in the same session, the onboarding block is
   **not** appended again (it is only shown once per WebSocket session).

---

## Why a reference table?

The onboarding questions are stored in the database instead of being hard-coded
so that:

- They can be edited **without redeploying** the application.
- They can be activated / deactivated (`is_active`) and reordered
  (`display_order`) at runtime.
- They can be grouped by `category` for UI rendering.
- They can be audited and versioned alongside other Digital Twin data.

---

## Database

### Table: `onboarding_questions`

| Column           | Type          | Nullable | Notes                                              |
| ---------------- | ------------- | -------- | -------------------------------------------------- |
| `id`             | Integer (PK)  | no       | Surrogate key, auto-increment.                     |
| `question_text`  | String(500)   | no       | The full question shown to the user.              |
| `question_key`   | String(100)   | no       | Unique stable identifier for client mapping.      |
| `display_order`  | Integer       | no       | Order of presentation (ascending).                 |
| `is_active`      | Boolean       | no       | Soft-delete / enable flag (default `true`).        |
| `category`       | String(100)   | yes      | Optional grouping label.                          |
| `description`    | Text          | yes      | Optional helper text.                             |

The table lives in the **same Digital Twin database** already configured via
`DATABASE_URL` / `docker-compose.yml` (`digital_twin` Postgres).

### Default seed questions

The ten default questions are seeded by `scripts/init_db.py`:

| # | `question_key`       | Question                                                                  | Category      |
| - | -------------------- | ------------------------------------------------------------------------- | ------------- |
| 1 | `company_name`       | What is your company name?                                                | company       |
| 2 | `industry`           | What industry does your company operate in?                               | company       |
| 3 | `employee_count`     | How many employees does your company have?                                | company       |
| 4 | `business_model`     | What is your primary business model?                                      | company       |
| 5 | `operating_countries`| Which country or countries does your company operate in?                 | company       |
| 6 | `products_services`  | What are the main products or services your company provides?            | offerings     |
| 7 | `primary_customers`  | Who are your primary customers?                                           | offerings     |
| 8 | `departments_teams`  | What are the main departments or teams in your company?                  | organization  |
| 9 | `challenges_goals`   | What are the main challenges or goals you want the AI assistant to help with? | goals     |
| 10| `info_type`          | What type of information should the AI assistant primarily help you with? | goals        |

---

## How to run / seed the database

The Docker Compose Postgres must be running:

```bash
docker compose up -d
```

Then create the tables (via Alembic) and seed the onboarding questions:

```bash
python -m scripts.init_db
```

This script is **idempotent**: it applies outstanding Alembic migrations and
only seeds when the `onboarding_questions` table is empty.

---

## WebSocket protocol additions

A new outgoing frame type was added:

### `onboarding` frame

```json
{
  "type": "onboarding",
  "payload": {
    "prompt_text": "\n\n---\nBefore we continue, please answer...\n1. What is your company name?\n...\n---",
    "questions": [
      {
        "question_key": "company_name",
        "question_text": "What is your company name?",
        "display_order": 1,
        "category": "company"
      }
    ]
  }
}
```

- `prompt_text`: a ready-to-display formatted block (also appended to the
  `end` frame's `text`).
- `questions`: the structured list, allowing the client to render a native form
  instead of the raw text if desired.

The `onboarding` frame is emitted **after** the `token` stream and **before**
the `end` frame, **only on the first chat message** of the session.

---

## Architecture & files touched

This implementation follows the existing layered architecture:

```
app/
├── domain/
│   └── models/
│       ├── __init__.py            (new)
│       └── onboarding.py          (new)  ORM model
├── Infrastructure/
│   └── databases/
│       ├── __init__.py            (new)
│       └── repositories/
│           ├── __init__.py        (new)
│           └── onboarding_repository.py (new)  data access
├── services/
│   └── onboarding_service.py      (new)  builds the prompt
├── schemas/
│   └── ws.py                      (edited)  onboarding frames
├── api/routes/chats/
│   └── ws_chat.py                 (edited)  integrates onboarding
└── main.py                        (edited)  startup table creation
scripts/
├── __init__.py                    (new)
└── init_db.py                     (new)  create + seed
```

Layering:

```
ws_chat.py (transport)
   └── OnboardingService (service)
         └── OnboardingQuestionRepository (infrastructure)
               └── OnboardingQuestion (domain model)
                     └── onboarding_questions table (Digital Twin DB)
```

---

## TODO items

The following items complete the feature end-to-end. Each is explained below.

### TODO 1 — Persist user answers

- [x] Create an `onboarding_answers` table (or `company_onboarding` table) to
      store the user's answers keyed by session id / user id.

**Explanation:** **Done.** The `onboarding_answers` table (UUID PK, JSONB
`answers` map, `status`, timestamps) is created by Alembic migration
`129c2b96a541`. The `OnboardingService` extracts answers via an LLM, merges
them across turns, and persists them. See
`docs/onboarding-answer-validation.md` for the full design.

---

### TODO 2 — Gate the conversation until answers are submitted

- [x] Block subsequent chat messages until the onboarding answers frame is
      received from the client.

**Explanation:** **Done.** `ws_chat.py` now gates the chat: while onboarding is
pending, every `chat` message is treated as an answer attempt. The server sends
an `onboarding_required` frame listing unanswered questions until all are
answered, then an `onboarding_complete` frame releases the chat. See
`docs/onboarding-answer-validation.md`.

---

### TODO 3 — Personalize the assistant using collected answers

- [ ] Once answers are captured, inject them into the system prompt
      (`SUPPORT_PROMPT`) so the assistant has company context.

**Explanation:** The whole point of onboarding is to tailor responses. After
TODO 1 & 2, the `ChatService` should load the stored answers and add a
"Company context" section to the system prompt (similar to how `RAG_PROMPT`
already accepts a `{context}` variable). This makes the assistant aware of the
user's company name, industry, employees, goals, etc.

---

### TODO 4 — User identity / session persistence

- [ ] Introduce a `user_id` (or reusable `session_id`) so onboarding is not
      repeated on every reconnect.

**Explanation:** Onboarding is currently shown once **per WebSocket connection**.
If a user reconnects, they see the questions again. A persistent user/session
identifier (token, cookie, or authenticated user) would let the server check
whether onboarding was already completed and skip it.

---

### TODO 5 — Admin CRUD API for onboarding questions

- [ ] Add REST endpoints to list, create, update, reorder, and deactivate
      onboarding questions.

**Explanation:** Because the questions live in the database, an admin interface
is needed to manage them without direct SQL access. Suggested routes under
`/onboarding/questions`: `GET`, `POST`, `PATCH /{id}`, `DELETE /{id}` (soft
delete via `is_active=false`). This keeps the reference table maintainable.

---

### TODO 6 — Validate the `onboarding_answers` payload

- [x] Define a Pydantic schema for the incoming answers frame and validate each
      required `question_key` is present.

**Explanation:** **Done.** The server extracts answers from free text via the LLM
and validates that every active `question_key` is present. Missing keys are
returned in the `onboarding_required` frame. A structured incoming frame is a
follow-up (see TODO 3 in `docs/onboarding-answer-validation.md`).

---

### TODO 7 — Tests for the onboarding flow

- [ ] Add unit tests for the repository, service, and an integration test for
      the WebSocket onboarding frame.

**Explanation:** `tests/test_websocket.py` only checks a plain chat. New tests
should cover: repository returns active questions ordered correctly; service
formats the prompt; the first WebSocket message yields an `onboarding` frame
and an `end` frame containing the questions block; the second message does not.

---

### TODO 8 — Database migrations tooling

- [x] Introduce Alembic (or equivalent) for versioned schema migrations instead
      of `create_all`.

**Explanation:** **Done.** Alembic is now configured (`alembic/`, `alembic.ini`)
and `scripts/init_db.py` runs `alembic upgrade head` instead of
`Base.metadata.create_all`. The initial migration
`8e7f429891dd_create_onboarding_questions_table` creates the table. Future
schema changes go through `alembic revision --autogenerate -m "..."` followed by
`alembic upgrade head`. `app/main.py` no longer calls `create_all` on startup.

---

### TODO 9 — Seed via migration / fixture, not only Python script

- [ ] Move the default questions into a versioned migration or a fixtures file
      so seeding is reproducible across environments.

**Explanation:** `scripts/init_db.py` seeds only when the table is empty. For
multi-environment deployments, the seed data should be tracked in version
control through migrations or a dedicated fixtures loader to guarantee
consistency.

---

### TODO 10 — Make the onboarding prompt wording configurable

- [ ] Allow the intro/outro text of the onboarding block to be configured
      (settings or database) instead of hard-coded in `onboarding_service.py`.

**Explanation:** The phrasing ("Before we continue, please answer...") is
currently hard-coded. Brands may want to customize this copy. Storing it in a
`settings` table or `.env` would make it adjustable without a code change,
consistent with the "no redeploy" philosophy of using a reference table.
