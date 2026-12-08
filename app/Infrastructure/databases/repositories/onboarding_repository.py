"""Repository for ``OnboardingQuestion`` persistence.

A repository encapsulates all data access for a given aggregate, keeping
SQLAlchemy queries out of the service / route layers. This follows the
existing project convention where services depend on infrastructure
components rather than touching the database directly.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models.onboarding import OnboardingQuestion


class OnboardingQuestionRepository:
    """Read/write access to the ``onboarding_questions`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_active_questions(
        self,
    ) -> list[OnboardingQuestion]:
        """Return all active onboarding questions ordered for display.

        Active questions are those with ``is_active = True``. They are
        returned ordered by ``display_order`` ascending, then by ``id``
        so the ordering is deterministic even when ``display_order`` is
        not explicitly set.
        """

        stmt = (
            select(OnboardingQuestion)
            .where(OnboardingQuestion.is_active.is_(True))
            .order_by(
                OnboardingQuestion.display_order.asc(),
                OnboardingQuestion.id.asc(),
            )
        )

        return list(
            self._db.execute(stmt).scalars().all()
        )

    def get_all(self) -> list[OnboardingQuestion]:
        """Return every question (active and inactive)."""

        stmt = (
            select(OnboardingQuestion)
            .order_by(
                OnboardingQuestion.display_order.asc(),
                OnboardingQuestion.id.asc(),
            )
        )

        return list(
            self._db.execute(stmt).scalars().all()
        )

    def add(
        self,
        question: OnboardingQuestion,
    ) -> OnboardingQuestion:
        """Insert a new question and flush to obtain its id."""

        self._db.add(question)
        self._db.flush()
        return question

    def commit(self) -> None:
        self._db.commit()
