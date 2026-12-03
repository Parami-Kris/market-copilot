import math
import re
from functools import lru_cache

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import get_settings
from app.rag.ingest import COLLECTION_NAME

# L2 distance from the MiniLM embedding space; chunks farther than this from
# the query are treated as "not actually in the KB" rather than force-fitting
# an answer, and the question escalates to web search. Off-topic questions
# (sport, food, geography) score 1.18+; a borderline one that slips in is
# still caught by the answerer replying NOT_IN_KB.
CONFIDENCE_THRESHOLD = 1.22

# Keyword matching on top of embeddings: MiniLM handles short acronym queries
# poorly ("ELSS", "golden cross" landed on the gold section), while the exact
# term in a section heading or body is a strong signal. A chunk covering all
# of a query's distinctive words has its distance reduced by up to this much.
KEYWORD_BOOST = 0.45

_STOPWORDS = set(
    "a an the is are was were be been do does did what which who whom how why when where can could should would "
    "will i me my we our you your it its this that these those of in on at to for from by with and or not no "
    "if than then so as about into over after before vs versus tell explain mean means meaning define give "
    "much many there any some get got".split()
)


def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9&/+-]+", text.lower()) if w not in _STOPWORDS and len(w) >= 2]


@lru_cache
def _get_collection():
    settings = get_settings()
    client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
    return client.get_collection(COLLECTION_NAME, embedding_function=DefaultEmbeddingFunction())


@lru_cache
def _corpus() -> tuple[list[dict], dict[str, float]]:
    """Every chunk with its term set, plus inverse document frequencies."""
    data = _get_collection().get(include=["documents", "metadatas"])
    chunks = []
    for cid, text, meta in zip(data["ids"], data["documents"], data["metadatas"]):
        heading = text.split("\n", 1)[0]
        chunks.append(
            {
                "id": cid,
                "text": text,
                "source": meta["source"],
                "doc_title": meta["doc_title"],
                "terms": set(_terms(text)),
                "heading_terms": set(_terms(heading)),
            }
        )
    df: dict[str, int] = {}
    for c in chunks:
        for t in c["terms"]:
            df[t] = df.get(t, 0) + 1
    n = len(chunks)
    idf = {t: math.log((n + 1) / (d + 0.5)) for t, d in df.items()}
    return chunks, idf


def _keyword_scores(query: str) -> dict[str, float]:
    """0-1 per chunk: share of the query's (idf-weighted) distinctive words it
    contains, counting a heading match double."""
    chunks, idf = _corpus()
    terms = set(_terms(query))
    weights = {t: idf.get(t, 0.0) for t in terms}
    total = sum(weights.values())
    if total <= 0:
        return {}
    scores = {}
    for c in chunks:
        got = sum(w * (1.0 if t in c["heading_terms"] else 0.6) for t, w in weights.items() if t in c["terms"])
        if got:
            scores[c["id"]] = min(1.0, got / total)
    return scores


def query_kb(query: str, k: int = 4) -> list[dict]:
    collection = _get_collection()
    result = collection.query(query_texts=[query], n_results=min(10, collection.count()))
    hits: dict[str, dict] = {}
    for cid, text, meta, distance in zip(
        result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        hits[cid] = {"text": text, "source": meta["source"], "doc_title": meta["doc_title"], "distance": distance}

    # Chunks the embedding search missed but that match the words exactly
    # enter with a neutral distance, then everything gets the keyword boost.
    keyword = _keyword_scores(query)
    chunks, _ = _corpus()
    by_id = {c["id"]: c for c in chunks}
    for cid, score in keyword.items():
        if cid not in hits and score >= 0.5:
            c = by_id[cid]
            hits[cid] = {"text": c["text"], "source": c["source"], "doc_title": c["doc_title"], "distance": 1.45}
    for cid, hit in hits.items():
        hit["distance"] = round(hit["distance"] - KEYWORD_BOOST * keyword.get(cid, 0.0), 4)
    return sorted(hits.values(), key=lambda h: h["distance"])[:k]


def is_in_scope(hits: list[dict]) -> bool:
    return bool(hits) and hits[0]["distance"] <= CONFIDENCE_THRESHOLD
