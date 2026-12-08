from functools import lru_cache

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.config import get_settings


@lru_cache
def get_embedding_model() -> GoogleGenerativeAIEmbeddings:

    settings = get_settings()

    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001",
        google_api_key=settings.gemini_api_key,
        task_type="RETRIEVAL_DOCUMENT",
    )