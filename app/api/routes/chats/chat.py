from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.chat_services import ChatService


router = APIRouter(prefix="/chat", tags=["Chat"])


class ChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=5000
    )


class ChatResponse(BaseModel):
    answer: str


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:

    service = ChatService()

    answer = service.ask(request.message)

    return ChatResponse(
        answer=answer
    )