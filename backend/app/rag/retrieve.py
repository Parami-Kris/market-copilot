from functools import lru_cache

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import get_settings
from app.rag.ingest import COLLECTION_NAME

# L2 distance from the MiniLM embedding space; chunks farther than this from
# the query are treated as "not actually in the KB" rather than force-fitting
# an answer — this is the trigger point for escalating to web search once
# that node exists.
CONFIDENCE_THRESHOLD = 1.1


@lru_cache
def _get_collection():
    settings = get_settings()
    client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
    return client.get_collection(COLLECTION_NAME, embedding_function=DefaultEmbeddingFunction())


def query_kb(query: str, k: int = 4) -> list[dict]:
    collection = _get_collection()
    result = collection.query(query_texts=[query], n_results=k)

    hits = []
    for text, meta, distance in zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        hits.append({"text": text, "source": meta["source"], "doc_title": meta["doc_title"], "distance": distance})
    return hits


def is_in_scope(hits: list[dict]) -> bool:
    return bool(hits) and hits[0]["distance"] <= CONFIDENCE_THRESHOLD
