from collections.abc import AsyncIterator

from app.Infrastructure.llm.gemini import get_chat_model
from app.Infrastructure.llm.prompts import SUPPORT_PROMPT


class ChatService:
    """Service responsible for AI chat operations."""

    def __init__(self) -> None:
        model = get_chat_model()

        self.chain = SUPPORT_PROMPT | model

    def ask(self, question: str) -> str:
        """Generate a complete response."""

        response = self.chain.invoke(
            {
                "message": question,
            }
        )

        return response.content

    async def astream(
        self,
        question: str,
    ) -> AsyncIterator[str]:
        """Stream the AI response chunk by chunk."""

        async for chunk in self.chain.astream(
            {
                "message": question,
            }
        ):
            if chunk.content:
                yield chunk.content