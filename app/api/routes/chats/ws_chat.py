"""Streaming WebSocket route for chat.

Endpoint: ``ws://<host>/ws/chat``

Protocol (JSON envelope, both directions)::

    {"type": "chat", "payload": {"message": "Hello"}}

Server replies with successive ``token`` frames and a final ``end`` frame::

    {"type": "token", "payload": {"text": "Hel"}}
    {"type": "token", "payload": {"text": "lo"}}
    {"type": "end",   "payload": {"text": "Hello, how can I help?"}}

On validation/dispatch errors the server sends an ``error`` frame and keeps
the connection open so the client can retry with a well-formed message.
"""

import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.schemas.ws import (
    ChatPayload,
    ErrorPayload,
    EndPayload,
    OnboardingCompletePayload,
    OnboardingPayload,
    OnboardingQuestionItem,
    OnboardingRequiredPayload,
    OnboardingRequiredQuestionItem,
    TokenPayload,
    WSErrorMessage,
    WSEndMessage,
    WSIncomingMessage,
    WSOnboardingCompleteMessage,
    WSOnboardingMessage,
    WSOnboardingRequiredMessage,
    WSTokenMessage,
)
from app.services.chat_services import ChatService
from app.services.chat_session_service import ChatSessionService
from app.services.employee_validation_service import (
    EmployeeValidationService,
)
from app.services.onboarding_service import OnboardingService


logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket"])


async def send_error(
    websocket: WebSocket,
    message: str,
) -> None:
    await websocket.send_json(
        WSErrorMessage(
            payload=ErrorPayload(
                message=message,
            )
        ).model_dump()
    )


async def _emit_end(
    websocket: WebSocket,
    text: str,
) -> None:
    """Send a final ``end`` frame with the given text."""

    await websocket.send_json(
        WSEndMessage(
            payload=EndPayload(
                text=text,
            )
        ).model_dump()
    )


async def handle_onboarding_answer(
    websocket: WebSocket,
    onboarding: OnboardingService,
    payload: ChatPayload,
    session_state: dict,
    chat_session_service: ChatSessionService,
) -> None:
    """Process a user message as an onboarding-answer attempt.

    Extracts structured answers from the free-text message, merges them
    with previously collected answers, validates completeness, persists
    to the ``onboarding_answers`` table, and either:

    - emits ``onboarding_required`` (still missing answers) and an ``end``
      frame listing the remaining questions, OR
    - emits ``onboarding_complete`` (all answered) and lets the caller
      resume normal chat.

    The ``session_id`` issued on the user's first validated message is
    echoed back in every onboarding frame so the client can include it
    on every subsequent message.

    ``session_state`` carries ``answer_id`` and ``answers`` across turns.
    """

    result = onboarding.extract_and_validate_answers(
        user_message=payload.message,
        existing_answer_id=session_state.get("answer_id"),
        existing_answers=session_state.get("answers"),
    )

    # Persist the running state for the next turn.
    session_state["answer_id"] = result.answer_id
    session_state["answers"] = result.extracted_answers

    # The session_id was issued up-front; surface it on every frame.
    session_id = session_state.get("session_id")
    session_id_str = str(session_id) if session_id is not None else ""

    # Persist the user's onboarding-answer message and the assistant
    # response so the full conversation history is captured for every
    # turn — including onboarding.
    if session_id is not None:
        chat_session_service.add_user_message(
            session_id=session_id,
            content=payload.message,
        )

    if result.is_complete:
        # Onboarding is done — send a thank-you text chunk (as a token
        # frame so the UI can display it) followed by an end frame, then
        # the structured onboarding_complete frame with the persisted
        # answers.
        thank_you_text = (
            "Thank you for answering all the onboarding questions! "
            "You can now continue with the chat."
        )

        await websocket.send_json(
            WSTokenMessage(
                payload=TokenPayload(
                    text=thank_you_text,
                )
            ).model_dump()
        )

        await _emit_end(
            websocket,
            thank_you_text,
        )

        await websocket.send_json(
            WSOnboardingCompleteMessage(
                payload=OnboardingCompletePayload(
                    answer_id=str(result.answer_id) if result.answer_id else "",
                    answers=result.extracted_answers,
                    session_id=session_id_str,
                )
            ).model_dump()
        )

        # Persist the assistant's thank-you response.
        if session_id is not None:
            chat_session_service.add_assistant_message(
                session_id=session_id,
                content=thank_you_text,
            )

        session_state["onboarding_pending"] = False
        return

    # Still missing answers — ask the user again.
    missing_items = [
        OnboardingRequiredQuestionItem(
            question_key=q.question_key,
            question_text=q.question_text,
            display_order=q.display_order,
            category=q.category,
        )
        for q in result.missing_questions
    ]

    await websocket.send_json(
        WSOnboardingRequiredMessage(
            payload=OnboardingRequiredPayload(
                prompt_text=result.follow_up_text,
                answered_keys=result.answered_keys,
                missing_questions=missing_items,
                answer_id=str(result.answer_id) if result.answer_id else None,
                session_id=session_id_str or None,
                is_complete=False,
            )
        ).model_dump()
    )

    await _emit_end(
        websocket,
        result.follow_up_text,
    )

    # Persist the assistant's follow-up response.
    if session_id is not None:
        chat_session_service.add_assistant_message(
            session_id=session_id,
            content=result.follow_up_text,
        )


async def _validate_session_id(
    websocket: WebSocket,
    payload: ChatPayload,
    session_state: dict,
) -> bool:
    """Validate the ``session_id`` sent by the client.

    Once onboarding is complete the server issues a ``session_id`` and
    stores it in ``session_state``.  Every subsequent chat message must
    include that same id.  This function returns ``True`` when the
    message may proceed, or ``False`` after sending an ``error`` frame.

    Rules:
    - While onboarding is still pending, no session id is expected.
    - After onboarding completes, the client must send a ``session_id``
      that matches the one stored in ``session_state``.
    """

    expected = session_state.get("session_id")

    # Onboarding not yet complete — nothing to validate.
    if expected is None:
        return True

    if not payload.session_id:
        await send_error(
            websocket,
            "session_id is required for chat messages after onboarding.",
        )
        return False

    try:
        provided = uuid.UUID(payload.session_id)
    except (ValueError, AttributeError):
        await send_error(
            websocket,
            "session_id is not a valid UUID.",
        )
        return False

    if provided != expected:
        await send_error(
            websocket,
            "session_id does not match the active chat session.",
        )
        return False

    return True


async def _emit_employee_required(
    websocket: WebSocket,
    validation_message: str,
) -> None:
    """Send an assistant response asking for a valid employee code."""

    await websocket.send_json(
        WSTokenMessage(
            payload=TokenPayload(
                text=validation_message,
            )
        ).model_dump()
    )

    await _emit_end(
        websocket,
        validation_message,
    )


async def _handle_first_valid_message(
    websocket: WebSocket,
    onboarding: OnboardingService,
    chat_session_service: ChatSessionService,
    session_state: dict,
) -> None:
    """Issue a session id and emit the onboarding questions.

    Called once the user's first message has been validated against the
    ``employee_ids`` table.  Performs the following up-front:

    1. Generates a new ``session_id`` (UUID).
    2. Creates an ``onboarding_answers`` row pre-populated with the
       session id and the validated employee id.
    3. Creates a ``chat_sessions`` row keyed by the session id, storing
       the user's first message for preview rendering and as the first
       user message.
    4. Emits a confirmation message and the onboarding questions, with
       the ``session_id`` included in the ``onboarding`` frame so the
       client can echo it back on every subsequent message.

    The raw first message is NOT forwarded to the AI because the model
    has no knowledge of employee records.
    """

    employee_id = session_state["employee_id"]

    # Issue the session id up-front so it can be validated on every
    # subsequent message.
    session_id = uuid.uuid4()
    session_state["session_id"] = session_id

    # Create the onboarding-answer row with the session id and the
    # validated employee id.  Subsequent answer turns will update this
    # row.
    answer_id = onboarding.start_onboarding(
        session_id=session_id,
        employee_id=employee_id,
    )
    session_state["answer_id"] = answer_id

    # Create the chat-session row up-front so the conversation history
    # (starting from the first message) is captured even before
    # onboarding completes.  The first user message is persisted inside
    # create_session so the history starts from the very first message.
    first_message = session_state.get("first_message")
    chat_session_service.create_session(
        session_id=session_id,
        employee_id=employee_id,
        first_message=first_message,
    )

    confirmation = (
        f"Your employee code {employee_id} has been verified. "
        "Before we continue, please answer the following onboarding "
        "questions so I can assist you better."
    )

    # Send the confirmation as a token frame so the UI can display it.
    await websocket.send_json(
        WSTokenMessage(
            payload=TokenPayload(
                text=confirmation,
            )
        ).model_dump()
    )

    # Fetch and emit the onboarding questions, including the session id.
    onboarding_block = ""
    prompt = onboarding.get_onboarding_prompt()
    if prompt.has_questions:
        onboarding_block = prompt.prompt_text

        questions = onboarding.get_active_questions()
        items = [
            OnboardingQuestionItem(
                question_key=q.question_key,
                question_text=q.question_text,
                display_order=q.display_order,
                category=q.category,
            )
            for q in questions
        ]

        await websocket.send_json(
            WSOnboardingMessage(
                payload=OnboardingPayload(
                    prompt_text=prompt.prompt_text,
                    questions=items,
                    session_id=str(session_id),
                    employee_id=employee_id,
                )
            ).model_dump()
        )

    assistant_reply = confirmation + onboarding_block

    await _emit_end(
        websocket,
        assistant_reply,
    )

    # Persist the assistant's confirmation + onboarding questions as an
    # assistant message so the conversation history includes the first
    # assistant response.
    chat_session_service.add_assistant_message(
        session_id=session_id,
        content=assistant_reply,
    )


async def handle_chat(
    websocket: WebSocket,
    service: ChatService,
    payload: ChatPayload,
    session_state: dict,
    chat_session_service: ChatSessionService,
) -> None:
    """Stream an AI reply for a post-onboarding chat message.

    The first message (employee-id validation + onboarding) is handled
    separately by ``_handle_first_valid_message``; this function only
    runs once onboarding is complete and a valid ``session_id`` has been
    confirmed.
    """

    full_answer: list[str] = []

    try:
        async for token in service.astream(
            payload.message
        ):
            full_answer.append(token)

            await websocket.send_json(
                WSTokenMessage(
                    payload=TokenPayload(
                        text=token,
                    )
                ).model_dump()
            )

        final_text = "".join(full_answer)

        await websocket.send_json(
            WSEndMessage(
                payload=EndPayload(
                    text=final_text,
                )
            ).model_dump()
        )

        # Persist the user message and the assistant reply so the
        # full conversation history can be reconstructed later.
        session_id = session_state.get("session_id")
        if session_id is not None:
            chat_session_service.add_user_message(
                session_id=session_id,
                content=payload.message,
            )
            chat_session_service.add_assistant_message(
                session_id=session_id,
                content=final_text,
            )

    except Exception:
        logger.exception("Chat streaming failed")

        await send_error(
            websocket,
            "Failed to generate response. Please try again.",
        )


@router.websocket("/ws/chat")
async def chat_websocket(
    websocket: WebSocket,
) -> None:

    await websocket.accept()

    logger.info(
        "WebSocket client connected: /ws/chat"
    )

    service = ChatService()
    onboarding = OnboardingService()
    chat_session_service = ChatSessionService()
    employee_validation = EmployeeValidationService()

    # Per-session onboarding state.
    session_state: dict = {
        "employee_id": None,
        "onboarding_shown": False,
        "onboarding_pending": False,
        "answer_id": None,
        "answers": {},
        "session_id": None,
        "first_message": None,
    }

    try:
        while True:

            try:
                message = await websocket.receive_json()

            except ValueError:
                await send_error(
                    websocket,
                    "Message must be valid JSON.",
                )
                continue

            try:
                incoming = WSIncomingMessage.model_validate(
                    message
                )

            except Exception:
                await send_error(
                    websocket,
                    "Invalid message format.",
                )
                continue

            if incoming.type == "chat":

                # The very first message must contain a known, active
                # employee identifier before onboarding can begin.  This
                # is validated up-front so an invalid code never reaches
                # the AI and never triggers onboarding.  No session_id
                # exists yet, so it is not validated here.
                if session_state["first_message"] is None:
                    validation = employee_validation.validate_message(
                        incoming.payload.message,
                    )

                    if not validation.is_valid:
                        await _emit_employee_required(
                            websocket,
                            validation.message,
                        )
                        continue

                    # Valid employee id — store the state, issue the
                    # session id, create the onboarding-answer and
                    # chat-session rows, emit a confirmation plus the
                    # onboarding questions, and mark onboarding as
                    # pending.  The raw message is NOT forwarded to the
                    # AI because the model has no knowledge of employee
                    # records.
                    session_state["employee_id"] = validation.employee_id
                    session_state["first_message"] = incoming.payload.message

                    await _handle_first_valid_message(
                        websocket,
                        onboarding,
                        chat_session_service,
                        session_state,
                    )

                    session_state["onboarding_shown"] = True
                    session_state["onboarding_pending"] = True
                    continue

                # From the second message onward, the session_id is
                # known and must be validated on every message — whether
                # it is an onboarding answer or a post-onboarding chat
                # message.
                if not await _validate_session_id(
                    websocket,
                    incoming.payload,
                    session_state,
                ):
                    continue

                # If onboarding questions are pending, treat the message
                # as an answer attempt instead of forwarding to the AI.
                if session_state["onboarding_pending"]:
                    await handle_onboarding_answer(
                        websocket,
                        onboarding,
                        incoming.payload,
                        session_state,
                        chat_session_service,
                    )
                    continue

                await handle_chat(
                    websocket,
                    service,
                    incoming.payload,
                    session_state=session_state,
                    chat_session_service=chat_session_service,
                )

    except WebSocketDisconnect:

        logger.info(
            "WebSocket client disconnected: /ws/chat"
        )

    except Exception:

        logger.exception(
            "Unexpected WebSocket error"
        )