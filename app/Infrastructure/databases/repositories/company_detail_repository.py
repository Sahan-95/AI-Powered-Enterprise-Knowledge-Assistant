"""Repository for ``CompanyDetail`` persistence.

Encapsulates all data access for the ``company_details`` table so the
service layer never touches SQLAlchemy directly.
"""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models.company_detail import CompanyDetail


class CompanyDetailRepository:
    """Read/write access to the ``company_details`` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_onboarding_answer_id(
        self,
        onboarding_answer_id: uuid.UUID,
    ) -> Optional[CompanyDetail]:
        """Return the company-details row linked to an onboarding answer."""

        stmt = select(CompanyDetail).where(
            CompanyDetail.onboarding_answer_id == onboarding_answer_id
        )
        return self._db.execute(stmt).scalar_one_or_none()

    def create_from_answers(
        self,
        onboarding_answer_id: uuid.UUID,
        answers: dict,
    ) -> CompanyDetail:
        """Insert a ``company_details`` row from a flat answers map.

        ``answers`` is the ``question_key -> value`` map stored on the
        ``onboarding_answers`` row.  Single-value keys become string
        columns; multi-value keys become JSONB arrays.
        """

        detail = CompanyDetail(
            onboarding_answer_id=onboarding_answer_id,
            company_name=_as_str(answers.get("company_name")),
            industry=_as_str(answers.get("industry")),
            employee_count=_as_str(answers.get("employee_count")),
            business_model=_as_str(answers.get("business_model")),
            operating_countries=_as_list(answers.get("operating_countries")),
            products_services=_as_list(answers.get("products_services")),
            primary_customers=_as_list(answers.get("primary_customers")),
            departments_teams=_as_list(answers.get("departments_teams")),
            challenges_goals=_as_list(answers.get("challenges_goals")),
            info_type=_as_list(answers.get("info_type")),
        )
        self._db.add(detail)
        self._db.flush()
        return detail

    def commit(self) -> None:
        self._db.commit()


def _as_str(value) -> Optional[str]:
    """Coerce a scalar answer into a string (or ``None``)."""

    if value is None:
        return None
    if isinstance(value, list):
        # If a list was provided for a single-value field, join it.
        return ", ".join(str(v) for v in value) if value else None
    return str(value)


def _as_list(value) -> Optional[list]:
    """Coerce an answer into a list of strings (or ``None``)."""

    if value is None:
        return None
    if isinstance(value, list):
        return [str(v) for v in value] if value else None
    return [str(value)]
