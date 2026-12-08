"""SQLAlchemy ORM model for onboarding questions.

The onboarding questions are stored in the Digital Twin database so they
can be maintained without code changes. When a user sends their first
message to the chat assistant, the active questions are fetched from this
table, appended to the AI response and presented back to the user as a
mandatory step before the conversation can continue.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class OnboardingQuestion(Base):
    """Reference table holding the onboarding questions.

    Attributes:
        id: Surrogate primary key.
        question_text: The full question shown to the user.
        question_key: Stable identifier used by the front-end/clients
            to map answers back to a specific question. Must be unique.
        display_order: Order in which the questions are presented.
            Lower numbers are shown first.
        is_active: Soft-delete flag. Only active questions are fetched
            and displayed to users.
        category: Optional grouping label (e.g. ``company``,
            ``customers``, ``goals``) to keep related questions together.
        description: Optional helper text shown under the question.
    """

    __tablename__ = "onboarding_questions"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    question_text: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    question_key: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    category: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    def __repr__(self) -> str:
        return (
            f"OnboardingQuestion(id={self.id!r}, "
            f"question_key={self.question_key!r}, "
            f"display_order={self.display_order!r})"
        )
