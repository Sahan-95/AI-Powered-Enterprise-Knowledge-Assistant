from functools import lru_cache

from langchain_postgres import PGVector

from app.core.config import get_settings
from app.Infrastructure.rag.embeddings import get_embedding_model


@lru_cache
def get_vector_store() -> PGVector:

    settings = get_settings()

    embeddings = get_embedding_model()

    return PGVector(
        embeddings=embeddings,
        collection_name="company_documents",
        connection=settings.database_url,
        use_jsonb=True,
    )