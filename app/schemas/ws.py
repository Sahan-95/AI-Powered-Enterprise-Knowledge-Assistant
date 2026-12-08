from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ChatPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(
        min_length=1,
        max_length=5000,
    )
    session_id: Optional[str] = Field(
        default=None,
        description=(
            "Chat session id issued by the server once onboarding "
            "completes.  Required for every message after onboarding "
            "so the server can validate the message belongs to the "
            "same session."
        ),
    )


class WSIncomingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["chat"]
    payload: ChatPayload


class TokenPayload(BaseModel):
    text: str


class EndPayload(BaseModel):
    text: str


class OnboardingQuestionItem(BaseModel):
    """A single onboarding question sent to the client."""

    question_key: str
    question_text: str
    display_order: int
    category: Optional[str] = None


class OnboardingPayload(BaseModel):
    """Payload for the ``onboarding`` frame.

    Contains the formatted prompt text (ready to be appended to the
    assistant message) plus the structured list of questions so the
    client can render them natively if desired.  The ``session_id`` is
    issued up-front (on the user's first validated message) and must be
    echoed back by the client on every subsequent message.
    """

    prompt_text: str
    questions: list[OnboardingQuestionItem]
    session_id: str
    employee_id: Optional[str] = None


class OnboardingRequiredQuestionItem(BaseModel):
    """A single still-unanswered question sent to the client."""

    question_key: str
    question_text: str
    display_order: int
    category: Optional[str] = None


class OnboardingRequiredPayload(BaseModel):
    """Payload for the ``onboarding_required`` frame.

    Sent when the user has provided some but not all answers.  Lists the
    questions that are still unanswered so the client can re-render the
    form for just those items.
    """

    prompt_text: str
    answered_keys: list[str]
    missing_questions: list[OnboardingRequiredQuestionItem]
    answer_id: Optional[str] = None
    session_id: Optional[str] = None
    is_complete: bool = False


class OnboardingCompletePayload(BaseModel):
    """Payload for the ``onboarding_complete`` frame.

    Sent once every active question has been answered.  Includes the
    final persisted answers (keyed by ``question_key``), the answer row
    UUID, and the ``session_id`` the client must send on every
    subsequent chat message.
    """

    answer_id: str
    answers: dict[str, Any]
    session_id: str


class ErrorPayload(BaseModel):
    message: str


class WSTokenMessage(BaseModel):
    type: Literal["token"] = "token"
    payload: TokenPayload


class WSEndMessage(BaseModel):
    type: Literal["end"] = "end"
    payload: EndPayload


class WSErrorMessage(BaseModel):
    type: Literal["error"] = "error"
    payload: ErrorPayload


class WSOnboardingMessage(BaseModel):
    type: Literal["onboarding"] = "onboarding"
    payload: OnboardingPayload


class WSOnboardingRequiredMessage(BaseModel):
    type: Literal["onboarding_required"] = "onboarding_required"
    payload: OnboardingRequiredPayload


class WSOnboardingCompleteMessage(BaseModel):
    type: Literal["onboarding_complete"] = "onboarding_complete"
    payload: OnboardingCompletePayload