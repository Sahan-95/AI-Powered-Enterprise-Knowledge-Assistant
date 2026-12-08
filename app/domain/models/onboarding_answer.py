"""SQLAlchemy ORM model for onboarding answers.

A single row stores the complete set of answers a user gave to the
onboarding questions, keyed by ``question_key``.  Each onboarding
session is identified by a UUID so answers can be correlated across
messages without requiring user authentication.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class OnboardingAnswer(Base):
    """Persisted answers for one onboarding session.

    Attributes:
        id: UUID primary key (generated client-side via ``uuid4``).
        answers: JSONB map of ``question_key -> answer``.  An answer may
            be a string or a list of strings (e.g. multiple countries).
        status: ``incomplete`` while the user is still answering,
            ``complete`` once every active question has an answer.
        session_id: UUID of the chat session this onboarding belongs to.
            Populated **as soon as the user's first message is
            validated** (before any onboarding answers are collected) so
            the client can reference it on every subsequent message.  The
            client must send this value back on every chat message so the
            server can validate that the message belongs to the same
            session.
        employee_id: The validated employee code (e.g. ``DT/EMP/000001``)
            that the user supplied on their first message.  Populated at
            the same time as ``session_id``.
        created_at: Row creation timestamp (server default).
        updated_at: Last update timestamp (server default, updated on
            every write).
    """

    __tablename__ = "onboarding_answers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    answers: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="incomplete",
    )
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        default=None,
    )
    employee_id: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"OnboardingAnswer(id={self.id!r}, "
            f"status={self.status!r})"
        )
