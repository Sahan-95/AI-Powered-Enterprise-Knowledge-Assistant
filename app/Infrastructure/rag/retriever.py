from functools import lru_cache

from langchain_core.retrievers import BaseRetriever

from app.Infrastructure.rag.vector_store import get_vector_store


@lru_cache
def get_retriever() -> BaseRetriever:

    vector_store = get_vector_store()

    return vector_store.as_retriever(
        search_kwargs={
            "k": 4,
        }
    )