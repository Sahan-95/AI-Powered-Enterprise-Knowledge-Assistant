"""SQLAlchemy ORM model for individual chat messages.

Each row represents a single message in a chat session — either a user
message (the question) or an assistant message (the AI's answer).  Messages
are ordered within a session by ``sequence_number`` so the full
conversation can be reconstructed deterministically.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ChatMessage(Base):
    """A single user or assistant message within a ``ChatSession``.

    Attributes:
        id: UUID primary key (generated client-side via ``uuid4``).
        session_id: Foreign key to ``chat_sessions.id``.  Identifies
            which conversation the message belongs to.
        role: The author of the message — ``"user"`` for user questions
            or ``"assistant"`` for AI answers.
        content: The full text of the message.
        sequence_number: 1-based position of the message within the
            session.  Keeps the conversation ordered.
        created_at: Row creation timestamp (server default).
    """

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"ChatMessage(id={self.id!r}, "
            f"session_id={self.session_id!r}, "
            f"role={self.role!r}, "
            f"sequence_number={self.sequence_number!r})"
        )
