# Onboarding Answer Validation & Persistence

> Status: **Implemented (core)** — follow-up TODOs below.

## Overview

When a user sends their first message, the assistant shows the 10 onboarding
questions (fetched from the `onboarding_questions` table). The chat is then
**gated**: until the user answers *all* active questions, every subsequent
message is treated as an **onboarding answer attempt** rather than a normal
chat.

The flow:

1. **First message** → AI streams its answer, then an `onboarding` frame with
   the 10 questions. Chat becomes **pending**.
2. **Answer attempts** → an LLM extracts structured answers from the user's
   free-text message, merges them with previously collected answers, and
   validates completeness.
   - If **some questions are still unanswered** → server sends an
     `onboarding_required` frame listing the remaining questions and an `end`
     frame asking the user to answer them. Chat stays **pending**.
   - If **all questions are answered** → server sends an
     `onboarding_complete` frame with the final answers and a UUID. Chat
     gating is released.
3. **After completion** → normal chat resumes (`token` + `end`).

Answers are persisted to the `onboarding_answers` table with a UUID, keyed by
`question_key`.

### Example partial-answer scenario

The user answers 7 of 10 questions (misses #4, #7, #10):

```
User answers: 1, 2, 3, 5, 6, 8, 9
Missing:      4 (business model), 7 (primary customers), 10 (info type)
```

The server extracts the 7 answers, persists them with `status=incomplete`,
and replies with an `onboarding_required` frame listing questions 4, 7, 10:

> *"Thanks for those answers! However, before we can continue, please also
> answer the remaining onboarding questions:*
> *1. What is your primary business model?*
> *2. Who are your primary customers?*
> *3. What type of information should the AI assistant primarily help you with?*
> *Please reply with your answers for these questions so we can continue the chat."*

On the next message the user answers 4, 7, 10. The server merges them with the
stored 7, marks `status=complete`, and releases the chat.

---

## Database

### Table: `onboarding_answers`

Created via Alembic migration `129c2b96a541_create_onboarding_answers_table`
(chained to `8e7f429891dd`).

| Column       | Type                  | Nullable | Notes                                                      |
| ------------ | --------------------- | -------- | ---------------------------------------------------------- |
| `id`         | UUID (PK)             | no       | `uuid4`, generated on insert.                             |
| `answers`    | JSONB                 | no       | Map of `question_key -> answer` (string or list of strings). |
| `status`     | String(20)            | no       | `incomplete` while answering, `complete` when all answered.  |
| `created_at` | DateTime (tz)         | no       | Server default `now()`.                                    |
| `updated_at` | DateTime (tz)         | no       | Server default `now()`, updated on each write.             |

### Example stored row

```json
{
  "id": "f3b8a1c2-...-uuid4",
  "answers": {
    "company_name": "Acme Technologies",
    "industry": "Technology",
    "employee_count": "51-200",
    "business_model": "B2B",
    "operating_countries": ["Sri Lanka", "United Kingdom"],
    "products_services": ["SaaS", "Cloud Solutions"],
    "primary_customers": ["Enterprise companies"],
    "departments_teams": ["Engineering", "Sales", "Support"],
    "challenges_goals": ["Customer support", "Internal knowledge management"],
    "info_type": ["Products and services", "Technical documentation"]
  },
  "status": "complete",
  "created_at": "2026-09-29T12:30:00+00:00",
  "updated_at": "2026-09-29T12:31:00+00:00"
}
```

---

## WebSocket protocol additions

Three new outgoing frame types (in addition to the existing `onboarding`):

### `onboarding_required` (partial answers — chat still gated)

```json
{
  "type": "onboarding_required",
  "payload": {
    "prompt_text": "\n\n---\nThanks for those answers!...\n1. What is your primary business model?\n...\n---",
    "answered_keys": ["company_name", "industry", "employee_count", "operating_countries", "products_services", "departments_teams", "challenges_goals"],
    "missing_questions": [
      { "question_key": "business_model", "question_text": "What is your primary business model?", "display_order": 4, "category": "company" },
      { "question_key": "primary_customers", "question_text": "Who are your primary customers?", "display_order": 7, "category": "offerings" },
      { "question_key": "info_type", "question_text": "What type of information should the AI assistant primarily help you with?", "display_order": 10, "category": "goals" }
    ],
    "answer_id": "f3b8a1c2-...-uuid4",
    "is_complete": false
  }
}
```
Followed by an `end` frame whose `text` is the follow-up prompt.

### `onboarding_complete` (all answered — chat released)

```json
{
  "type": "onboarding_complete",
  "payload": {
    "answer_id": "f3b8a1c2-...-uuid4",
    "answers": { "company_name": "Acme Corp", "industry": "logistics", "..." : "..." }
  }
}
```

### Frame ordering per turn

| Turn | Frames sent |
|------|-------------|
| First message | `token`*… → `onboarding` → `end` (answer + questions block) |
| Partial answer | `onboarding_required` → `end` (follow-up prompt) |
| Final answer | `onboarding_complete` |
| Normal chat (after) | `token`*… → `end` |

---

## Architecture & files

```
app/
├── domain/models/
│   └── onboarding_answer.py              (new)  OnboardingAnswer ORM model
├── Infrastructure/databases/repositories/
│   └── onboarding_answer_repository.py   (new)  answers CRUD
├── Infrastructure/llm/
│   └── prompts.py                         (edited)  ONBOARDING_EXTRACTION_PROMPT
├── services/
│   └── onboarding_service.py             (edited)  extract + validate + persist
├── schemas/
│   └── ws.py                              (edited)  onboarding_required/complete frames
├── api/routes/chats/
│   └── ws_chat.py                         (edited)  answer-gating flow
alembic/
├── env.py                                (edited)  import OnboardingAnswer
└── versions/
    └── ..._create_onboarding_answers_table.py  (new)  migration
bruno/
└── Chat WebSocket.bru                     (edited)  partial-answer test flow
```

### Layering

```
ws_chat.py (transport + gating)
   └── OnboardingService.extract_and_validate_answers (service)
         ├── LLM extraction (ONBOARDING_EXTRACTION_PROMPT)
         ├── OnboardingAnswerRepository (persist)
         └── OnboardingQuestionRepository (active question keys)
```

### How the LLM extracts answers

`ONBOARDING_EXTRACTION_PROMPT` receives the active questions (as JSON) and the
user's free-text reply, and returns a strict JSON object mapping
`question_key -> value`. The service merges this with previously stored
answers (so follow-up turns accumulate), then computes which active keys are
still missing. The prompt instructs the model to **omit** keys the user did
not address and to **never invent** answers.

---

## How to run / migrate

```bash
docker compose up -d
source .venv/bin/activate
python -m scripts.init_db          # applies migrations + seeds questions
uvicorn app.main:app --reload
```

The `onboarding_answers` table is created by migration
`129c2b96a541_create_onboarding_answers_table`.

---

## TODO items

### TODO 1 — Personalize the assistant with stored answers

- [ ] Inject the completed onboarding answers into the system prompt
      (`SUPPORT_PROMPT`) as a "Company context" section once onboarding is
      complete.

**Explanation:** The whole point of collecting answers is to tailor
responses. After `onboarding_complete`, the `ChatService` should load the
stored answers (by `answer_id`) and add them to the system prompt so the
assistant knows the user's company name, industry, goals, etc. This mirrors
how `RAG_PROMPT` already accepts a `{context}` variable.

---

### TODO 2 — Persist onboarding answer_id across reconnects

- [ ] Make the `answer_id` survive a WebSocket reconnect so a returning user
      does not redo onboarding.

**Explanation:** Currently onboarding is tracked per WebSocket session. If the
client disconnects and reconnects, the server has no memory of the previous
`answer_id` and will show the questions again. The client should send the
`answer_id` (e.g. in a hello/auth frame) on reconnect so the server can look
up the stored answers and skip or resume onboarding.

---

### TODO 3 — Structured answer submission frame

- [ ] Add an incoming `{"type": "onboarding_answers", "payload": {...}}` frame
      so clients can submit answers as structured JSON instead of free text.

**Explanation:** Today the server parses answers from free text via the LLM,
which is flexible but non-deterministic and costs an LLM call per attempt. A
structured incoming frame would let a form-based UI submit answers directly,
bypassing extraction. The free-text path can remain as a fallback.

---

### TODO 4 — Validate answer value types per question

- [ ] Enforce expected value types (string vs list) and length constraints per
      `question_key`.

**Explanation:** The model stores arbitrary JSONB. Some questions expect a
single string (company name) and some expect a list (countries, departments).
A per-question schema/metadata column could drive validation so the stored
data is consistent. This also helps downstream personalisation consume the
answers safely.

---

### TODO 5 — Admin CRUD for onboarding answers

- [ ] Add read/list endpoints (admin-scoped) to inspect and export stored
      onboarding answers.

**Explanation:** The answers table currently has no HTTP surface. For
analytics and debugging, an admin should be able to list answers (optionally
filtered by status) and view a single row by UUID.

---

### TODO 6 — Unit + integration tests for the gating flow

- [ ] Add tests covering: partial answer → `onboarding_required`, completion →
      `onboarding_complete`, persistence of merged answers, and that normal
      chat is blocked until complete.

**Explanation:** The gating logic has several branches (first message, partial
answer, complete answer, post-completion chat). Tests should mock the LLM
extraction to return deterministic JSON and assert on the emitted frame types,
the persisted `onboarding_answers` row, and the `status` transitions.

---

### TODO 7 — Guard against LLM extraction failures

- [ ] When the LLM fails to extract any answers, prompt the user clearly
      instead of silently treating the message as "no answers".

**Explanation:** If the extraction call errors or returns unparseable JSON,
`extract_and_validate_answers` currently treats everything as missing and
re-asks all questions, which can loop. A distinct fallback message ("I
couldn't read your answers, could you rephrase them?") plus a retry cap
would improve UX.

---

### TODO 8 — Index the answers JSONB for querying

- [ ] Add a GIN index on the `answers` JSONB column for key-based lookups.

**Explanation:** Future analytics or personalisation lookups (e.g. "all
companies in the logistics industry") will query inside the JSONB. A GIN index
on `answers` makes those queries efficient. This should be added as a new
Alembic migration.
