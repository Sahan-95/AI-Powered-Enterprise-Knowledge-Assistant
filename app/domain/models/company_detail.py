"""SQLAlchemy ORM model for company details.

When an onboarding session reaches ``complete`` status, the collected
answers are flattened into a dedicated ``company_details`` row.  Each
row is identified by a UUID and links back to the source
``onboarding_answers`` row via a foreign key.

Single-value answers (company name, industry, employee count, business
model) are stored as typed columns.  Multi-value answers (operating
countries, products/services, primary customers, departments, goals,
information types) are stored as JSONB arrays so they can be queried and
indexed efficiently.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class CompanyDetail(Base):
    """Flattened company profile derived from a completed onboarding.

    Attributes:
        id: UUID primary key (generated client-side via ``uuid4``).
        onboarding_answer_id: Foreign key to ``onboarding_answers.id``.
            One company-details row per completed onboarding session.
        company_name: The company's name (single string).
        industry: The industry the company operates in (single string).
        employee_count: Size band, e.g. ``"51-200"`` (single string).
        business_model: Primary business model, e.g. ``"B2B"``.
        operating_countries: JSONB array of country names.
        products_services: JSONB array of products/services offered.
        primary_customers: JSONB array of primary customer segments.
        departments_teams: JSONB array of department/team names.
        challenges_goals: JSONB array of challenges/goals for the AI.
        info_type: JSONB array of information types the AI should help with.
        created_at: Row creation timestamp (server default).
        updated_at: Last update timestamp (server default, updated on
            every write).
    """

    __tablename__ = "company_details"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    onboarding_answer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("onboarding_answers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    company_name: Mapped[Optional[str]] = mapped_column(
        String(300),
        nullable=True,
    )
    industry: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
    )
    employee_count: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )
    business_model: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    operating_countries: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
    )
    products_services: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
    )
    primary_customers: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
    )
    departments_teams: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
    )
    challenges_goals: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
    )
    info_type: Mapped[Optional[list]] = mapped_column(
        JSONB,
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
            f"CompanyDetail(id={self.id!r}, "
            f"company_name={self.company_name!r})"
        )
