"""Repository for ``ChatSession`` persistence.

Encapsulates all data access for the ``chat_sessions`` table so the
service layer never touches SQLAlchemy directly.
"""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models.chat_session import ChatSession


class ChatSessionRepository:
    """Read/write access to the ``chat_sessions`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        session_id: uuid.UUID,
        employee_id: Optional[str] = None,
        first_message: Optional[str] = None,
        title: Optional[str] = None,
    ) -> ChatSession:
        """Insert a new chat-session row.

        Args:
            session_id: The UUID issued on the user's first validated
                message.  This is the value the client sends back on
                every message.
            employee_id: The validated employee code (e.g.
                ``DT/EMP/000001``) supplied on the first message.
            first_message: The user's first chat message, stored
                separately for preview rendering.
            title: Optional human-readable title.
        """

        session = ChatSession(
            id=session_id,
            employee_id=employee_id,
            first_message=first_message,
            title=title,
        )

        self._db.add(session)
        self._db.flush()
        return session

    def get_by_id(
        self,
        session_id: uuid.UUID,
    ) -> Optional[ChatSession]:
        """Return a chat-session row by id, or ``None``."""

        return self._db.get(ChatSession, session_id)

    def update_title(
        self,
        session_id: uuid.UUID,
        title: str,
    ) -> Optional[ChatSession]:
        """Update the title of a chat session."""

        row = self.get_by_id(session_id)
        if row is None:
            return None
        row.title = title
        self._db.flush()
        return row

    def commit(self) -> None:
        self._db.commit()
