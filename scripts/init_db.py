"""Database initialization and seeding.

Run with:

    python -m scripts.init_db

This script:
1. Applies Alembic migrations to create/update the schema (including
   ``onboarding_questions``) in the configured Digital Twin database.
2. Seeds the ``onboarding_questions`` table with the default set of
   onboarding questions if the table is empty.

It is idempotent: running it multiple times will not duplicate the
questions or drop existing data.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Union

from app.database.session import SessionLocal
# Import models so they are registered on Base.metadata.
from app.domain.models.onboarding import OnboardingQuestion  # noqa: F401
from app.Infrastructure.databases.repositories.onboarding_repository import (
    OnboardingQuestionRepository,
)


logger = logging.getLogger(__name__)


DEFAULT_QUESTIONS: List[Dict[str, Union[str, int]]] = [
    {
        "question_key": "company_name",
        "question_text": "What is your company name?",
        "display_order": 1,
        "category": "company",
    },
    {
        "question_key": "industry",
        "question_text": "What industry does your company operate in?",
        "display_order": 2,
        "category": "company",
    },
    {
        "question_key": "employee_count",
        "question_text": "How many employees does your company have?",
        "display_order": 3,
        "category": "company",
    },
    {
        "question_key": "business_model",
        "question_text": "What is your primary business model?",
        "display_order": 4,
        "category": "company",
    },
    {
        "question_key": "operating_countries",
        "question_text": "Which country or countries does your company operate in?",
        "display_order": 5,
        "category": "company",
    },
    {
        "question_key": "products_services",
        "question_text": "What are the main products or services your company provides?",
        "display_order": 6,
        "category": "offerings",
    },
    {
        "question_key": "primary_customers",
        "question_text": "Who are your primary customers?",
        "display_order": 7,
        "category": "offerings",
    },
    {
        "question_key": "departments_teams",
        "question_text": "What are the main departments or teams in your company?",
        "display_order": 8,
        "category": "organization",
    },
    {
        "question_key": "challenges_goals",
        "question_text": "What are the main challenges or goals you want the AI assistant to help with?",
        "display_order": 9,
        "category": "goals",
    },
    {
        "question_key": "info_type",
        "question_text": "What type of information should the AI assistant primarily help you with?",
        "display_order": 10,
        "category": "goals",
    },
]


def create_tables() -> None:
    """Apply Alembic migrations to create/update all tables.

    Schema is owned by Alembic, so we run ``alembic upgrade head`` rather
    than ``Base.metadata.create_all``. This keeps schema changes versioned.
    """

    from alembic import command
    from alembic.config import Config
    import os

    logger.info("Applying Alembic migrations...")

    ini_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "alembic.ini",
    )
    alembic_cfg = Config(ini_path)
    command.upgrade(alembic_cfg, "head")

    logger.info("Database tables are ready.")


def seed_onboarding_questions() -> None:
    """Seed default onboarding questions if the table is empty."""

    db = SessionLocal()

    try:
        repository = OnboardingQuestionRepository(db)

        existing = repository.get_all()

        if existing:
            logger.info(
                "onboarding_questions already has %d rows; skipping seed.",
                len(existing),
            )
            return

        for data in DEFAULT_QUESTIONS:
            repository.add(
                OnboardingQuestion(
                    question_text=str(data["question_text"]),
                    question_key=str(data["question_key"]),
                    display_order=int(data["display_order"]),
                    is_active=True,
                    category=str(data.get("category")),
                )
            )

        repository.commit()

        logger.info(
            "Seeded %d onboarding questions.",
            len(DEFAULT_QUESTIONS),
        )

    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    create_tables()
    seed_onboarding_questions()


if __name__ == "__main__":
    main()
