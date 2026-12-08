"""Repository for ``ChatMessage`` persistence.

Encapsulates all data access for the ``chat_messages`` table so the
service layer never touches SQLAlchemy directly.
"""

from __future__ import annotations

import uuid
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.models.chat_message import ChatMessage


class ChatMessageRepository:
    """Read/write access to the ``chat_messages`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add_message(
        self,
        session_id: uuid.UUID,
        role: str,
        content: str,
    ) -> ChatMessage:
        """Append a message to a chat session.

        The ``sequence_number`` is auto-computed as
        ``max(existing) + 1`` (or ``1`` for the first message) so the
        conversation stays ordered without the caller having to track it.
        """

        next_seq = self._next_sequence_number(session_id)

        message = ChatMessage(
            session_id=session_id,
            role=role,
            content=content,
            sequence_number=next_seq,
        )
        self._db.add(message)
        self._db.flush()
        return message

    def get_by_session(
        self,
        session_id: uuid.UUID,
    ) -> List[ChatMessage]:
        """Return all messages for a session ordered by sequence."""

        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.sequence_number.asc())
        )
        return list(self._db.execute(stmt).scalars().all())

    def get_recent(
        self,
        session_id: uuid.UUID,
        limit: int = 50,
    ) -> List[ChatMessage]:
        """Return the most recent ``limit`` messages for a session.

        Ordered oldest-first so the caller can render them directly.
        """

        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.sequence_number.desc())
            .limit(limit)
        )
        rows = list(self._db.execute(stmt).scalars().all())
        rows.reverse()
        return rows

    def commit(self) -> None:
        self._db.commit()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _next_sequence_number(
        self,
        session_id: uuid.UUID,
    ) -> int:
        """Return the next sequence number for a session (1-based)."""

        stmt = select(func.max(ChatMessage.sequence_number)).where(
            ChatMessage.session_id == session_id
        )
        current = self._db.execute(stmt).scalar_one_or_none()
        return (current or 0) + 1
