"""SQLAlchemy ORM model for chat sessions.

A ``ChatSession`` row is created as soon as the user's first message is
validated against the ``employee_ids`` table and the server issues a
``session_id``.  It groups every user/assistant message exchange that
belongs to a single conversation so the chat history can be reconstructed
later.

The ``session_id`` is the same UUID that is sent to the client in the
``onboarding`` frame and validated on every subsequent chat message.  The
``first_message`` column stores the user's very first chat message (the
one that triggered the onboarding flow) so a preview can be rendered in a
recent-chats list without joining to messages.

Note: the ``onboarding_answers`` row is no longer linked from this table.
The session is created **before** onboarding answers are collected, so
the relationship is reversed — ``onboarding_answers.session_id`` points
back to ``chat_sessions.id`` instead.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ChatSession(Base):
    """A single chat conversation scoped to one validated employee code.

    Attributes:
        id: UUID primary key (generated client-side via ``uuid4``).
            This is the value sent to the client as ``session_id``.
        employee_id: The validated employee code (e.g.
            ``DT/EMP/000001``) supplied on the user's first message.
        first_message: The user's first chat message (the message that
            triggered the onboarding flow).  Stored separately so a
            recent-chats preview can be rendered without a join.
        title: Optional human-readable title for the session.  Defaults
            to a truncated form of ``first_message``.
        created_at: Row creation timestamp (server default).
        updated_at: Last update timestamp (server default, updated on
            every write — e.g. when a new message is appended).
    """

    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    employee_id: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )
    first_message: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    title: Mapped[Optional[str]] = mapped_column(
        String(300),
        nullable=True,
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
            f"ChatSession(id={self.id!r}, "
            f"employee_id={self.employee_id!r}, "
            f"title={self.title!r})"
        )
