"""Onboarding service.

This service bridges the persistence layer (``OnboardingQuestionRepository``
and ``OnboardingAnswerRepository``) and the chat layer.  It is responsible
for:

1. Fetching the active onboarding questions from the database.
2. Formatting them into a human-readable block appended to the first AI
   response.
3. Extracting structured answers from the user's free-text reply using the
   LLM.
4. Validating that every active question has been answered; when some are
   missing, building a follow-up prompt that lists the unanswered questions
   so the AI assistant can ask the user again.
5. Persisting the collected answers (keyed by ``question_key``) to the
   ``onboarding_answers`` table with a UUID.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.Infrastructure.databases.repositories.onboarding_answer_repository import (
    OnboardingAnswerRepository,
)
from app.Infrastructure.databases.repositories.onboarding_repository import (
    OnboardingQuestionRepository,
)
from app.Infrastructure.databases.repositories.company_detail_repository import (
    CompanyDetailRepository,
)
from app.Infrastructure.llm.gemini import get_chat_model
from app.Infrastructure.llm.prompts import ONBOARDING_EXTRACTION_PROMPT
from app.database.session import SessionLocal
from app.domain.models.onboarding import OnboardingQuestion


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OnboardingPrompt:
    """Result of building the onboarding prompt.

    Attributes:
        has_questions: ``True`` when at least one active question exists.
        prompt_text: The formatted block to append to the AI response.
            Empty when there are no active questions.
        question_count: Number of questions included in the prompt.
    """

    has_questions: bool
    prompt_text: str
    question_count: int


@dataclass(frozen=True)
class AnswerValidationResult:
    """Outcome of extracting and validating a user's answers.

    Attributes:
        is_complete: ``True`` when every active question has an answer.
        extracted_answers: Map of ``question_key -> answer`` parsed from
            the user's message (may be partial).
        answered_keys: The keys that were answered.
        missing_questions: The ``OnboardingQuestion`` objects for which no
            answer was found, in display order.
        follow_up_text: A formatted block asking the user to answer the
            remaining questions.  Empty when ``is_complete`` is ``True``.
        answer_id: UUID of the persisted ``OnboardingAnswer`` row.
        session_id: UUID of the chat session associated with this
            onboarding.  Populated only when ``is_complete`` is ``True``;
            ``None`` otherwise.
    """

    is_complete: bool
    extracted_answers: Dict[str, Any]
    answered_keys: List[str]
    missing_questions: List[OnboardingQuestion]
    follow_up_text: str = ""
    answer_id: Optional[uuid.UUID] = None
    session_id: Optional[uuid.UUID] = None


def _format_questions(
    questions: list[OnboardingQuestion],
) -> str:
    """Render the questions as a numbered list block."""

    lines = [
        "\n\n---",
        "Before we continue, please answer the following onboarding "
        "questions so I can assist you better. You must answer these "
        "before we can proceed with the chat:",
        "",
    ]

    for index, question in enumerate(
        questions,
        start=1,
    ):
        lines.append(f"{index}. {question.question_text}")

    lines.extend(
        [
            "",
            "Please reply with your answers and then we can continue "
            "with the conversation.",
            "---",
        ]
    )

    return "\n".join(lines)


def _format_missing_questions(
    missing_questions: List[OnboardingQuestion],
) -> str:
    """Render only the unanswered questions as a follow-up prompt."""

    lines = [
        "\n\n---",
        "Thanks for those answers!  However, before we can continue, "
        "please also answer the remaining onboarding questions:",
        "",
    ]

    for index, question in enumerate(
        missing_questions,
        start=1,
    ):
        lines.append(f"{index}. {question.question_text}")

    lines.extend(
        [
            "",
            "Please reply with your answers for these questions so we "
            "can continue the chat.",
            "---",
        ]
    )

    return "\n".join(lines)


def _questions_to_json_spec(
    questions: List[OnboardingQuestion],
) -> str:
    """Serialise the questions into the JSON spec for the extraction prompt."""

    spec = [
        {
            "question_key": q.question_key,
            "question_text": q.question_text,
            "description": q.description or "",
        }
        for q in questions
    ]
    return json.dumps(spec, indent=2)


def _parse_extracted_answers(
    raw: str,
) -> Dict[str, Any]:
    """Best-effort parse of the LLM JSON output into a dict."""

    if not raw:
        return {}

    text = raw.strip()

    # Strip accidental markdown code fences.
    if text.startswith("```"):
        text = text.split("```", 2)
        if len(text) >= 2:
            text = text[1]
            if text.lower().startswith("json"):
                text = text[4:]
        text = text.strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Could not parse extracted answers as JSON: %s", raw)
        return {}

    if not isinstance(parsed, dict):
        return {}

    # Drop empty / null values so they are treated as "not answered".
    return {
        key: value
        for key, value in parsed.items()
        if value not in (None, "", [], {})
    }


class OnboardingService:
    """Builds and serves the onboarding questions prompt."""

    def __init__(
        self,
        repository: Optional[OnboardingQuestionRepository] = None,
        answer_repository: Optional[OnboardingAnswerRepository] = None,
        company_detail_repository: Optional[CompanyDetailRepository] = None,
    ) -> None:
        # Allow injection for testing; fall back to live sessions.
        if (
            repository is not None
            and answer_repository is not None
            and company_detail_repository is not None
        ):
            self._repository = repository
            self._answer_repository = answer_repository
            self._company_detail_repository = company_detail_repository
            self._owns_session = False
        else:
            self._session = SessionLocal()
            self._repository = OnboardingQuestionRepository(
                self._session
            )
            self._answer_repository = OnboardingAnswerRepository(
                self._session
            )
            self._company_detail_repository = CompanyDetailRepository(
                self._session
            )
            self._owns_session = True

    def get_active_questions(self) -> List[OnboardingQuestion]:
        """Expose the active questions for structured access (e.g. frames)."""

        return self._repository.get_active_questions()

    def start_onboarding(
        self,
        session_id: uuid.UUID,
        employee_id: str,
    ) -> uuid.UUID:
        """Create the onboarding-answer row up-front for a new session.

        Called once the user's first message has been validated against
        the ``employee_ids`` table.  Creates an ``onboarding_answers``
        row pre-populated with the issued ``session_id`` and the
        validated ``employee_id`` so subsequent answer turns can be
        linked back to this session.

        Returns:
            The ``answer_id`` (UUID) of the created row.
        """

        row = self._answer_repository.create_with_session(
            session_id=session_id,
            employee_id=employee_id,
        )
        self._answer_repository.commit()
        logger.info(
            "Started onboarding row %s for session %s (employee=%s)",
            row.id,
            session_id,
            employee_id,
        )
        return row.id

    def get_onboarding_prompt(self) -> OnboardingPrompt:
        """Fetch active questions and build the prompt block."""

        questions = self.get_active_questions()

        if not questions:
            return OnboardingPrompt(
                has_questions=False,
                prompt_text="",
                question_count=0,
            )

        return OnboardingPrompt(
            has_questions=True,
            prompt_text=_format_questions(questions),
            question_count=len(questions),
        )

    def extract_and_validate_answers(
        self,
        user_message: str,
        existing_answer_id: Optional[uuid.UUID] = None,
        existing_answers: Optional[Dict[str, Any]] = None,
    ) -> AnswerValidationResult:
        """Extract answers from a user message and validate completeness.

        Uses the LLM to parse the free-text reply into a structured map,
        merges it with any previously stored answers, then checks that
        every active question has been answered.  The merged result is
        persisted to ``onboarding_answers``.

        The ``session_id`` is **not** generated here.  It is issued
        up-front when the user's first message is validated and is
        passed through ``AnswerValidationResult.session_id`` so the
        caller can echo it back to the client.

        Args:
            user_message: The user's free-text reply.
            existing_answer_id: UUID of the existing answer row, if this
                is a follow-up turn.  ``None`` for the first attempt.
            existing_answers: Previously stored answers to merge with, if
                this is a follow-up turn.

        Returns:
            An ``AnswerValidationResult`` describing what was answered,
            what is still missing, and the persisted row id.
        """

        questions = self.get_active_questions()

        if not questions:
            return AnswerValidationResult(
                is_complete=True,
                extracted_answers={},
                answered_keys=[],
                missing_questions=[],
                follow_up_text="",
                answer_id=existing_answer_id,
            )

        # Ask the LLM to extract structured answers from the free text.
        extracted = self._extract_answers_with_llm(
            user_message,
            questions,
        )

        # Merge with previously collected answers (follow-up turns).
        merged: Dict[str, Any] = dict(existing_answers or {})
        merged.update(extracted)

        # Determine which keys are answered vs missing.
        active_keys = {q.question_key for q in questions}
        answered_keys = [k for k in merged.keys() if k in active_keys]
        missing_questions = [
            q for q in questions if q.question_key not in merged
        ]
        is_complete = len(missing_questions) == 0

        # Persist the merged answers.
        status = "complete" if is_complete else "incomplete"
        if existing_answer_id is not None:
            row = self._answer_repository.update_answers(
                existing_answer_id,
                merged,
                status,
            )
            answer_id = existing_answer_id if row else None
        else:
            row = self._answer_repository.create()
            self._answer_repository.update_answers(
                row.id,
                merged,
                status,
            )
            answer_id = row.id

        self._answer_repository.commit()

        # The session_id was issued up-front when the user's first
        # message was validated.  Look it up from the persisted answer
        # row so the caller can echo it back to the client in every
        # onboarding frame, regardless of completeness.
        session_id: Optional[uuid.UUID] = None
        if answer_id is not None:
            session_id = self._answer_repository.get_session_id(answer_id)

        # When onboarding is complete, flatten the answers into a
        # dedicated ``company_details`` row (idempotent: skip if one
        # already exists for this onboarding answer).
        if is_complete and answer_id is not None:
            self._create_company_detail(answer_id, merged)

        follow_up = ""
        if not is_complete:
            follow_up = _format_missing_questions(missing_questions)

        return AnswerValidationResult(
            is_complete=is_complete,
            extracted_answers=merged,
            answered_keys=answered_keys,
            missing_questions=missing_questions,
            follow_up_text=follow_up,
            answer_id=answer_id,
            session_id=session_id,
        )

    def _create_company_detail(
        self,
        answer_id: uuid.UUID,
        answers: Dict[str, Any],
    ) -> None:
        """Create a ``company_details`` row from the completed answers.

        Idempotent: if a row already exists for this onboarding answer it
        is left untouched, so re-running (e.g. backfill) is safe.
        """

        existing = self._company_detail_repository.get_by_onboarding_answer_id(
            answer_id
        )
        if existing is not None:
            return

        self._company_detail_repository.create_from_answers(
            answer_id,
            answers,
        )
        self._company_detail_repository.commit()

    def _extract_answers_with_llm(
        self,
        user_message: str,
        questions: List[OnboardingQuestion],
    ) -> Dict[str, Any]:
        """Call the LLM to extract answers; returns an empty dict on failure."""

        chain = ONBOARDING_EXTRACTION_PROMPT | get_chat_model()

        try:
            response = chain.invoke(
                {
                    "questions_json": _questions_to_json_spec(questions),
                    "user_message": user_message,
                }
            )
            return _parse_extracted_answers(response.content)
        except Exception:
            logger.exception("Onboarding answer extraction failed")
            return {}

    def close(self) -> None:
        """Release the database session if this service owns it."""

        if self._owns_session:
            self._session.close()

    def __enter__(self) -> OnboardingService:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
