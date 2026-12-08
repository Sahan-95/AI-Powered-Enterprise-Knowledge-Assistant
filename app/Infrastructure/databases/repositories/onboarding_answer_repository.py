"""Repository for ``OnboardingAnswer`` persistence.

Encapsulates all data access for the ``onboarding_answers`` table so the
service layer never touches SQLAlchemy directly.
"""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models.onboarding_answer import OnboardingAnswer


class OnboardingAnswerRepository:
    """Read/write access to the ``onboarding_answers`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self) -> OnboardingAnswer:
        """Insert a new empty onboarding-answer row and flush."""

        answer = OnboardingAnswer(answers={})
        self._db.add(answer)
        self._db.flush()
        return answer

    def create_with_session(
        self,
        session_id: uuid.UUID,
        employee_id: Optional[str] = None,
    ) -> OnboardingAnswer:
        """Insert a new onboarding-answer row with a pre-issued session id.

        Used when the user's first message has just been validated: the
        row is created up-front with a ``session_id`` and the validated
        ``employee_id`` so subsequent onboarding-answer turns can be
        linked back to this session.
        """

        answer = OnboardingAnswer(
            answers={},
            session_id=session_id,
            employee_id=employee_id,
        )
        self._db.add(answer)
        self._db.flush()
        return answer

    def get_by_id(
        self,
        answer_id: uuid.UUID,
    ) -> Optional[OnboardingAnswer]:
        """Return a row by id, or ``None`` if it does not exist."""

        return self._db.get(OnboardingAnswer, answer_id)

    def get_by_session_id(
        self,
        session_id: uuid.UUID,
    ) -> Optional[OnboardingAnswer]:
        """Return the onboarding-answer row for a session id, or ``None``."""

        return self._db.scalar(
            select(OnboardingAnswer).where(
                OnboardingAnswer.session_id == session_id
            )
        )

    def update_answers(
        self,
        answer_id: uuid.UUID,
        answers: dict,
        status: str,
    ) -> Optional[OnboardingAnswer]:
        """Replace the answers map and status for a given id."""

        row = self.get_by_id(answer_id)
        if row is None:
            return None

        row.answers = answers
        row.status = status
        self._db.flush()
        return row

    def update_session_id(
        self,
        answer_id: uuid.UUID,
        session_id: uuid.UUID,
    ) -> Optional[OnboardingAnswer]:
        """Set the ``session_id`` for a given onboarding-answer row.

        Called once when onboarding transitions to ``complete`` so the
        client can reference the session id for all subsequent chat
        messages.
        """

        row = self.get_by_id(answer_id)
        if row is None:
            return None

        row.session_id = session_id
        self._db.flush()
        return row

    def get_session_id(
        self,
        answer_id: uuid.UUID,
    ) -> Optional[uuid.UUID]:
        """Return the ``session_id`` stored on a row, or ``None``."""

        row = self.get_by_id(answer_id)
        if row is None:
            return None
        return row.session_id

    def commit(self) -> None:
        self._db.commit()
