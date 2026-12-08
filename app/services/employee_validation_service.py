"""Employee identifier validation service.

This service bridges the persistence layer (``EmployeeIdRepository``) and
the WebSocket chat layer.  It is responsible for:

1. Extracting a candidate employee identifier from the user's first
   free-text message using a simple, predictable pattern.
2. Looking up the candidate in the ``employee_ids`` reference table.
3. Reporting whether the identifier exists and is active so the chat
   route can decide whether to proceed to onboarding or ask again.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional

from app.Infrastructure.databases.repositories.employee_id_repository import (
    EmployeeIdRepository,
)
from app.database.session import SessionLocal


logger = logging.getLogger(__name__)

# Pattern that matches employee identifiers such as DT/EMP/000001.
_EMPLOYEE_ID_PATTERN = re.compile(
    r"\bDT/EMP/\d{6}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EmployeeValidationResult:
    """Outcome of validating a user's first message for an employee id.

    Attributes:
        is_valid: ``True`` only when an identifier was found, exists in
            the database, and is active.
        employee_id: The formatted identifier extracted from the message,
            or ``None`` when no identifier was found.
        message: Human-readable message suitable for returning to the
            user.  Empty when ``is_valid`` is ``True``.
    """

    is_valid: bool
    employee_id: Optional[str] = None
    message: str = ""


class EmployeeValidationService:
    """Validates employee identifiers supplied in the first chat message."""

    def __init__(
        self,
        repository: Optional[EmployeeIdRepository] = None,
    ) -> None:
        if repository is not None:
            self._repository = repository
            self._owns_session = False
        else:
            self._db = SessionLocal()
            self._repository = EmployeeIdRepository(self._db)
            self._owns_session = True

    def validate_message(
        self,
        message: str,
    ) -> EmployeeValidationResult:
        """Validate ``message`` for a known, active employee identifier.

        Args:
            message: The user's first chat message.

        Returns:
            ``EmployeeValidationResult`` describing whether the message
            contained a valid, active employee id.
        """

        candidate = self._extract_employee_id(message)

        if candidate is None:
            logger.info("No employee identifier found in first message")
            return EmployeeValidationResult(
                is_valid=False,
                message=(
                    "Please enter your employee code (e.g. DT/EMP/000001) "
                    "to continue."
                ),
            )

        normalized = candidate.upper()

        if not self._repository.is_active_employee(normalized):
            logger.info(
                "Employee identifier not found or inactive: %s",
                normalized,
            )
            return EmployeeValidationResult(
                is_valid=False,
                employee_id=normalized,
                message=(
                    "This code is not in our records. "
                    "Please enter the correct employee code."
                ),
            )

        logger.info(
            "Employee identifier validated: %s",
            normalized,
        )
        return EmployeeValidationResult(
            is_valid=True,
            employee_id=normalized,
        )

    @staticmethod
    def _extract_employee_id(
        message: str,
    ) -> Optional[str]:
        """Return the first employee identifier found in ``message``.

        The search is case-insensitive and only accepts the exact format
        ``DT/EMP/000001``.
        """

        match = _EMPLOYEE_ID_PATTERN.search(message)
        return match.group(0).upper() if match else None

    def close(self) -> None:
        """Release the database session if this service owns it."""

        if self._owns_session:
            self._db.close()

    def __enter__(self) -> EmployeeValidationService:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
