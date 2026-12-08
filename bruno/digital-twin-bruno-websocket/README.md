# Digital Twin WebSocket - Bruno Collection

This Bruno collection tests the FastAPI WebSocket chat endpoint, including
the **onboarding questions** feature, over a **single persistent connection**.

## WebSocket endpoint

ws://localhost:8000/ws/chat

## Prerequisites (one-time)

The onboarding questions must exist in the database. The `onboarding_questions`
table was already created on app startup; seed it once with the 10 default
questions:

```bash
source .venv/bin/activate
python -m scripts.init_db
```

Then start the server:

```bash
uvicorn app.main:app --reload
```

## Open in Bruno

1. Extract/copy this `digital-twin-bruno-websocket` folder into your FastAPI project.
2. Open Bruno.
3. Choose **Open Collection**.
4. Select this folder — the folder containing `bruno.json`.
5. Open **Chat WebSocket**.
6. Connect to the WebSocket.
7. Send each message **in order**, on the **same connection**, without
   disconnecting.

## The `Chat WebSocket` request

This single request contains **four** ordered messages on one persistent
WebSocket connection, so you can observe the full first-message-to-n-message
flow without reconnecting.

| # | Message | What it tests |
| - | ------- | ------------- |
| 1 | First message (triggers onboarding) | Server streams `token` frames, then an `onboarding` frame with the questions fetched from the DB, then an `end` frame containing the answer + the questions block. |
| 2 | Answer onboarding questions | A long message answering all 10 questions. No `onboarding` frame should appear again. |
| 3 | Follow-up question (no onboarding) | Normal chat — confirms onboarding is shown only once. |
| 4 | Continue conversation | Normal chat — continues the session. |

## Expected frames

### `token` frame (streamed, every chat message)
```json
{ "type": "token", "payload": { "text": "Hel" } }
```

### `onboarding` frame — first message ONLY
The questions come from the `onboarding_questions` table (10 rows seeded by
`scripts/init_db.py`):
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
      },
      {
        "question_key": "industry",
        "question_text": "What industry does your company operate in?",
        "display_order": 2,
        "category": "company"
      },
      {
        "question_key": "employee_count",
        "question_text": "How many employees does your company have?",
        "display_order": 3,
        "category": "company"
      },
      {
        "question_key": "business_model",
        "question_text": "What is your primary business model?",
        "display_order": 4,
        "category": "company"
      },
      {
        "question_key": "operating_countries",
        "question_text": "Which country or countries does your company operate in?",
        "display_order": 5,
        "category": "company"
      },
      {
        "question_key": "products_services",
        "question_text": "What are the main products or services your company provides?",
        "display_order": 6,
        "category": "offerings"
      },
      {
        "question_key": "primary_customers",
        "question_text": "Who are your primary customers?",
        "display_order": 7,
        "category": "offerings"
      },
      {
        "question_key": "departments_teams",
        "question_text": "What are the main departments or teams in your company?",
        "display_order": 8,
        "category": "organization"
      },
      {
        "question_key": "challenges_goals",
        "question_text": "What are the main challenges or goals you want the AI assistant to help with?",
        "display_order": 9,
        "category": "goals"
      },
      {
        "question_key": "info_type",
        "question_text": "What type of information should the AI assistant primarily help you with?",
        "display_order": 10,
        "category": "goals"
      }
    ]
  }
}
```

### `end` frame (final frame for each chat message)
On the **first** message the `text` is the AI answer concatenated with the
formatted onboarding questions block. On later messages it is just the AI
answer.
```json
{ "type": "end", "payload": { "text": "<AI answer><onboarding block>" } }
```

### `error` frame (validation / failure)
```json
{ "type": "error", "payload": { "message": "Invalid message format." } }
```

## How to interpret the results

- After **Message 1**, look for exactly one `onboarding` frame and an `end`
  frame whose `text` ends with the onboarding block (starts with `---`).
- After **Messages 2–4**, expect only `token` + `end` frames — **no**
  `onboarding` frame.
- If you disconnect and reconnect, Message 1 behavior repeats because
  onboarding is tracked per WebSocket session (see TODO 4 in
  `docs/onboarding-questions.md`).

## Important

The WebSocket URL is currently configured for local development:

```text
ws://localhost:8000/ws/chat
```
