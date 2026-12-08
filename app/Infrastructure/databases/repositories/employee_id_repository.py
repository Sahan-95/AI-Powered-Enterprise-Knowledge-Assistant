"""Repository for ``EmployeeId`` persistence.

Encapsulates all data access for the ``employee_ids`` reference table
so the service layer never touches SQLAlchemy directly.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models.employee_id import EmployeeId


class EmployeeIdRepository:
    """Read/write access to the ``employee_ids`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        employee_id: str,
        is_active: bool = True,
    ) -> EmployeeId:
        """Insert a new employee identifier row.

        Args:
            employee_id: The formatted employee identifier, e.g.
                ``DT/EMP/000001``.
            is_active: Whether the identifier is active.
        """

        row = EmployeeId(
            employee_id=employee_id,
            is_active=is_active,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def get_by_employee_id(
        self,
        employee_id: str,
    ) -> Optional[EmployeeId]:
        """Return a row by its formatted employee identifier, or ``None``."""

        return self._db.scalar(
            select(EmployeeId).where(EmployeeId.employee_id == employee_id)
        )

    def is_active_employee(
        self,
        employee_id: str,
    ) -> bool:
        """Return ``True`` if the identifier exists and is active."""

        row = self.get_by_employee_id(employee_id)
        return row is not None and row.is_active

    def commit(self) -> None:
        self._db.commit()
