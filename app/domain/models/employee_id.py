"""SQLAlchemy ORM model for employee reference identifiers.

The ``employee_ids`` table is a reference table that holds the pool of
valid employee identifiers used by the Digital Twin assistant.  Each
identifier follows the format ``DT/EMP/000001`` and carries an
``is_active`` flag so the system can validate both existence and status
when required by future features.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class EmployeeId(Base):
    """Reference table holding valid employee identifiers.

    Attributes:
        id: Surrogate primary key.
        employee_id: Human-readable employee identifier in the format
            ``DT/EMP/000001``.  Unique and immutable.
        is_active: Whether the identifier is currently active.  Inactive
            identifiers are treated as invalid during validation.
        created_at: Row creation timestamp (server default).
        updated_at: Last update timestamp (server default, updated on
            every write).
    """

    __tablename__ = "employee_ids"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        autoincrement=True,
    )
    employee_id: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        unique=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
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
            f"EmployeeId(id={self.id!r}, "
            f"employee_id={self.employee_id!r}, "
            f"is_active={self.is_active!r})"
        )
