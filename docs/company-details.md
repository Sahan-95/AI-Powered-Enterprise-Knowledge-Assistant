# Company Details Table

> Status: **Implemented (core)** — follow-up TODOs below.

## Overview

When an onboarding session reaches `complete` status, the collected answers
(stored as a JSONB map on `onboarding_answers.answers`) are **flattened into a
dedicated `company_details` row**. Each row is identified by a UUID and links
back to the source onboarding answer via a foreign key.

This gives the system a **queryable, typed company profile** per onboarding
session — single-value answers become string columns and multi-value answers
become JSONB array columns — instead of having to dig into the JSONB map every
time.

### When it is created

- **Automatically** — `OnboardingService.extract_and_validate_answers()`
  creates the `company_details` row the moment onboarding becomes complete
  (idempotent: it skips creation if a row already exists for that onboarding
  answer).
- **Backfill** — existing complete `onboarding_answers` rows were backfilled
  into `company_details` (see the "Backfill" section below).

---

## Database

### Table: `company_details`

Created via Alembic migration `650fc1d234cb_create_company_details_table`
(chained to `129c2b96a541`).

| Column                  | Type          | Nullable | Notes                                              |
| ----------------------- | ------------- | -------- | -------------------------------------------------- |
| `id`                    | UUID (PK)     | no       | `uuid4`, generated on insert.                      |
| `onboarding_answer_id`  | UUID (FK)     | no       | `→ onboarding_answers.id`, `ON DELETE CASCADE`, unique. |
| `company_name`          | String(300)   | yes      | Single-value answer.                              |
| `industry`              | String(200)   | yes      | Single-value answer.                              |
| `employee_count`        | String(50)    | yes      | Single-value answer (size band).                   |
| `business_model`        | String(100)   | yes      | Single-value answer.                              |
| `operating_countries`   | JSONB         | yes      | Array of country names.                           |
| `products_services`     | JSONB         | yes      | Array of products/services.                       |
| `primary_customers`     | JSONB         | yes      | Array of customer segments.                       |
| `departments_teams`     | JSONB         | yes      | Array of department/team names.                  |
| `challenges_goals`      | JSONB         | yes      | Array of challenges/goals.                        |
| `info_type`             | JSONB         | yes      | Array of information types.                       |
| `created_at`            | DateTime(tz)  | no       | Server default `now()`.                            |
| `updated_at`            | DateTime(tz)  | no       | Server default `now()`, updated on each write.      |

### Mapping from `onboarding_answers.answers` keys

| `question_key` (answers map) | `company_details` column   | Type        |
| ----------------------------- | -------------------------- | ----------- |
| `company_name`                | `company_name`             | String      |
| `industry`                    | `industry`                 | String      |
| `employee_count`              | `employee_count`           | String      |
| `business_model`              | `business_model`           | String      |
| `operating_countries`         | `operating_countries`      | JSONB array |
| `products_services`           | `products_services`        | JSONB array |
| `primary_customers`           | `primary_customers`        | JSONB array |
| `departments_teams`           | `departments_teams`        | JSONB array |
| `challenges_goals`            | `challenges_goals`         | JSONB array |
| `info_type`                   | `info_type`                | JSONB array |

### Example row

```json
{
  "id": "0261b412-0a46-4ee4-8e6e-87c7b4538538",
  "onboarding_answer_id": "3ddecf06-a705-42f3-9466-3c2cc4d8dfbd",
  "company_name": "Acme Technologies",
  "industry": "Technology",
  "employee_count": "51-200",
  "business_model": "B2B",
  "operating_countries": ["UK", "Sri Lanka"],
  "products_services": ["Cloud Solution", "SaaS"],
  "primary_customers": ["Enterprise companies"],
  "departments_teams": ["Sales", "Support", "Development"],
  "challenges_goals": ["Customer support", "Management"],
  "info_type": ["Products and services", "Technical decisions"],
  "created_at": "2026-09-29T09:45:26.777652+00:00",
  "updated_at": "2026-09-29T09:45:26.777652+00:00"
}
```

---

## Architecture & files

```
app/
├── domain/models/
│   └── company_detail.py                       (new)  CompanyDetail ORM model
├── Infrastructure/databases/repositories/
│   └── company_detail_repository.py            (new)  CRUD + create_from_answers
├── services/
│   └── onboarding_service.py                   (edited)  creates company_details on complete
alembic/
├── env.py                                      (edited)  import CompanyDetail
└── versions/
    └── ..._create_company_details_table.py      (new)  migration
```

### Layering

```
OnboardingService.extract_and_validate_answers (service)
   ├── OnboardingAnswerRepository (persist answers + status)
   └── CompanyDetailRepository.create_from_answers (flatten on complete)
         └── CompanyDetail (domain model)
               └── company_details table (Digital Twin DB)
```

### How flattening works

`CompanyDetailRepository.create_from_answers()` takes the
`question_key -> value` map and coerces each value into the right column type:

- Single-value keys (`company_name`, `industry`, `employee_count`,
  `business_model`) → string columns (a list is joined with `", "`).
- Multi-value keys (`operating_countries`, `products_services`, …) → JSONB
  arrays (a scalar is wrapped in a single-element list).

This keeps the typed columns clean and the array columns consistent.

---

## Backfill (already done)

The 3 existing `onboarding_answers` rows with `status='complete'` were
backfilled into `company_details` using the same idempotent
`_create_company_detail` method the service uses at runtime:

```python
from app.services.onboarding_service import OnboardingService
from app.database.session import get_engine
from sqlalchemy import text

eng = get_engine()
rows = eng.connect().execute(
    text("SELECT id, answers FROM onboarding_answers WHERE status='complete'")
).fetchall()

svc = OnboardingService()
try:
    for r in rows:
        svc._create_company_detail(r[0], dict(r[1]))
finally:
    svc.close()
```

Result: 3 `company_details` rows (Acme Technologies, NovaHealth Solutions,
Horizon Logistics Group). The method is idempotent, so re-running it is safe.

---

## How to run / migrate

```bash
docker compose up -d
source .venv/bin/activate
alembic upgrade head          # creates company_details
python -m scripts.init_db     # migrations + seed questions
uvicorn app.main:app --reload
```

The `company_details` table is created by migration
`650fc1d234cb_create_company_details_table`.

---

## TODO items

### TODO 1 — Personalize the assistant using company details

- [ ] Load the `company_details` row (by `onboarding_answer_id`) once
      onboarding completes and inject it into the system prompt
      (`SUPPORT_PROMPT`) as a "Company context" section.

**Explanation:** The whole point of flattening answers into typed columns is
to make personalisation easy. After `onboarding_complete`, the `ChatService`
should fetch the `company_details` row and add the company name, industry,
goals, etc. to the system prompt so the assistant's answers are tailored. This
mirrors how `RAG_PROMPT` already accepts a `{context}` variable.

---

### TODO 2 — REST API for company details

- [ ] Add read endpoints: `GET /companies` (list) and
      `GET /companies/{id}` (single), plus optionally
      `GET /onboarding/{answer_id}/company`.

**Explanation:** The `company_details` table currently has no HTTP surface.
For admin dashboards, analytics, and client display, read endpoints should
expose the typed company profiles. Writes should remain derived from
onboarding (no direct create/update) to keep a single source of truth.

---

### TODO 3 — Index JSONB array columns

- [ ] Add GIN indexes on the JSONB array columns (`operating_countries`,
      `products_services`, `primary_customers`, `departments_teams`,
      `challenges_goals`, `info_type`) for efficient containment queries.

**Explanation:** Future analytics or filtering (e.g. "all companies operating
in Sri Lanka") will query inside the JSONB arrays. A GIN index per column makes
those queries efficient. This should be added as a new Alembic migration.

---

### TODO 4 — Update company details when answers change

- [ ] If a completed onboarding's answers are edited later, update the
      linked `company_details` row instead of only creating it once.

**Explanation:** Currently `_create_company_detail` is create-only and skips
if a row already exists. If onboarding answers can be revised (e.g. an admin
correction), the `company_details` row should be updated to match. Add an
`update_from_answers` method to `CompanyDetailRepository` and call it when the
answers map changes after completion.

---

### TODO 5 — Link company details to a user identity

- [ ] Add an optional `user_id` column to `company_details` (and
      `onboarding_answers`) so a company profile is owned by a user rather
      than only by an onboarding session.

**Explanation:** Today `company_details` is linked only to an
`onboarding_answer_id`. Once user authentication exists, a `user_id` would let
multiple onboarding sessions update the same company profile and let the
assistant load "the user's company" directly.

---

### TODO 6 — Data validation / normalisation on flatten

- [ ] Normalise values during flattening (trim whitespace, title-case
      proper nouns, deduplicate array entries) and validate against expected
      types per column.

**Explanation:** The LLM extraction can produce inconsistent casing or
duplicates (e.g. `["SaaS", "saas"]`). A normalisation step in
`create_from_answers` would keep `company_details` clean and consistent for
analytics and display.

---

### TODO 7 — Tests for the company-details flow

- [ ] Add unit tests for `CompanyDetailRepository.create_from_answers`
      (single vs list coercion, empty handling) and an integration test that
      completing onboarding creates exactly one `company_details` row linked
      to the onboarding answer.

**Explanation:** The flattening logic has type-coercion branches that should
be pinned by tests, and the idempotent create-on-complete behaviour should be
verified end-to-end so re-runs don't duplicate rows.

---

### TODO 8 — Cascade behaviour verification

- [ ] Add a test confirming that deleting an `onboarding_answers` row
      cascades to its `company_details` row (`ON DELETE CASCADE`).

**Explanation:** The FK has `ondelete="CASCADE"`, but this should be verified
by a test so an accidental cleanup of onboarding data doesn't leave orphaned
company profiles.
