"""Chat session service.

This service bridges the persistence layer (``ChatSessionRepository`` and
``ChatMessageRepository``) and the WebSocket chat layer.  It is responsible
for:

1. Creating a ``ChatSession`` row as soon as the user's first message is
   validated, using the issued ``session_id``, the validated
   ``employee_id``, and storing the user's first message separately for
   preview rendering.
2. Appending user and assistant messages to a session so the full
   conversation history can be reconstructed later.
3. Retrieving recent chat history for a given session.
"""

from __future__ import annotations

import logging
import uuid
from typing import List, Optional

from app.Infrastructure.databases.repositories.chat_message_repository import (
    ChatMessageRepository,
)
from app.Infrastructure.databases.repositories.chat_session_repository import (
    ChatSessionRepository,
)
from app.database.session import SessionLocal
from app.domain.models.chat_message import ChatMessage
from app.domain.models.chat_session import ChatSession


logger = logging.getLogger(__name__)

# Maximum length of the first message used to derive a default title.
_TITLE_MAX_LENGTH = 80


def _derive_title(first_message: str) -> str:
    """Truncate the first message into a human-readable title."""

    title = first_message.strip()
    if len(title) <= _TITLE_MAX_LENGTH:
        return title
    return title[: _TITLE_MAX_LENGTH - 1].rstrip() + "…"


class ChatSessionService:
    """Manages chat sessions and their messages."""

    def __init__(
        self,
        session_repository: Optional[ChatSessionRepository] = None,
        message_repository: Optional[ChatMessageRepository] = None,
    ) -> None:
        # Allow injection for testing; fall back to live sessions.
        if session_repository is not None and message_repository is not None:
            self._session_repository = session_repository
            self._message_repository = message_repository
            self._owns_session = False
        else:
            self._db = SessionLocal()
            self._session_repository = ChatSessionRepository(self._db)
            self._message_repository = ChatMessageRepository(self._db)
            self._owns_session = True

    def create_session(
        self,
        session_id: uuid.UUID,
        employee_id: Optional[str] = None,
        first_message: Optional[str] = None,
    ) -> ChatSession:
        """Create a chat session row.

        Called once the user's first message has been validated against
        the ``employee_ids`` table.  ``first_message`` is the user's very
        first chat message (the one that triggered onboarding) and is
        stored separately for preview rendering.  The first user
        message is also persisted to ``chat_messages`` so the full
        conversation history is captured from the start.
        """

        title = _derive_title(first_message) if first_message else None

        session = self._session_repository.create(
            session_id=session_id,
            employee_id=employee_id,
            first_message=first_message,
            title=title,
        )
        self._session_repository.commit()

        # If a first message was provided, persist it as the first user
        # message in the session so the conversation history starts from
        # the very first message.
        if first_message:
            self._message_repository.add_message(
                session_id=session_id,
                role="user",
                content=first_message,
            )
            self._message_repository.commit()

        logger.info(
            "Created chat session %s (employee_id=%s)",
            session_id,
            employee_id,
        )
        return session

    def add_user_message(
        self,
        session_id: uuid.UUID,
        content: str,
    ) -> ChatMessage:
        """Persist a user message and return the row."""

        message = self._message_repository.add_message(
            session_id=session_id,
            role="user",
            content=content,
        )
        self._message_repository.commit()
        return message

    def add_assistant_message(
        self,
        session_id: uuid.UUID,
        content: str,
    ) -> ChatMessage:
        """Persist an assistant message and return the row."""

        message = self._message_repository.add_message(
            session_id=session_id,
            role="assistant",
            content=content,
        )
        self._message_repository.commit()
        return message

    def update_title(
        self,
        session_id: uuid.UUID,
        title: str,
    ) -> Optional[ChatSession]:
        """Update the title of a chat session."""

        session = self._session_repository.update_title(session_id, title)
        self._session_repository.commit()
        return session

    def get_session(
        self,
        session_id: uuid.UUID,
    ) -> Optional[ChatSession]:
        """Return the chat-session row, or ``None``."""

        return self._session_repository.get_by_id(session_id)

    def get_messages(
        self,
        session_id: uuid.UUID,
    ) -> List[ChatMessage]:
        """Return all messages for a session in chronological order."""

        return self._message_repository.get_by_session(session_id)

    def get_recent_messages(
        self,
        session_id: uuid.UUID,
        limit: int = 50,
    ) -> List[ChatMessage]:
        """Return the most recent ``limit`` messages (oldest-first)."""

        return self._message_repository.get_recent(session_id, limit=limit)

    def close(self) -> None:
        """Release the database session if this service owns it."""

        if self._owns_session:
            self._db.close()

    def __enter__(self) -> ChatSessionService:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
