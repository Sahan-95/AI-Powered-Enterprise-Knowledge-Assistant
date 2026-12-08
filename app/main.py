import logging

from fastapi import FastAPI

from app.api.routes.chats.chat import router as chat_router
from app.api.routes.chats.ws_chat import router as ws_chat_router


logging.basicConfig(level=logging.INFO)


app = FastAPI(
    title="Digital Twin API",
    version="1.0.0",
)


app.include_router(chat_router)
app.include_router(ws_chat_router)


@app.on_event("startup")
async def on_startup() -> None:
    """Application startup hook.

    Database schema is managed by Alembic migrations. Apply migrations
    with ``alembic upgrade head`` and seed with ``python -m scripts.init_db``
    before starting the server. Tables are intentionally NOT created here
    so that schema changes go through versioned migrations.
    """

    # Import the model so it is registered on Base.metadata for any
    # tooling that inspects it. No create_all is performed here.
    from app.domain.models.onboarding import OnboardingQuestion  # noqa: F401