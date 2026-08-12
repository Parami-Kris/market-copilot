"""Chunk the markdown KB corpus and index it into Chroma.

Chunking is per `## ` section rather than fixed-size windows — these docs
are FAQ-style, so each heading is already a self-contained unit of meaning,
which makes for cleaner retrieval than an arbitrary token window would.

Usage: run as a script from `backend/` with the venv active:
    python -m app.rag.ingest
"""

from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import get_settings

KB_DIR = Path(__file__).resolve().parents[3] / "data" / "kb"
COLLECTION_NAME = "market_copilot_kb"
MIN_CHUNK_CHARS = 40


def chunk_markdown(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    title_line = text.splitlines()[0]
    title = title_line.lstrip("#").strip() if title_line.startswith("#") else path.stem

    parts = text.split("\n## ")
    sections = [parts[0]] + [f"## {p}" for p in parts[1:]]

    chunks = []
    for i, section in enumerate(sections):
        section = section.strip()
        if len(section) < MIN_CHUNK_CHARS:
            continue
        chunks.append({"text": section, "source": path.name, "doc_title": title, "chunk_index": i})
    return chunks


def load_chunks() -> list[dict]:
    chunks = []
    for path in sorted(KB_DIR.glob("*.md")):
        chunks.extend(chunk_markdown(path))
    return chunks


def build_index() -> int:
    settings = get_settings()
    client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
    client.delete_collection(COLLECTION_NAME) if COLLECTION_NAME in {
        c.name for c in client.list_collections()
    } else None
    collection = client.create_collection(COLLECTION_NAME, embedding_function=DefaultEmbeddingFunction())

    chunks = load_chunks()
    collection.add(
        ids=[f"{c['source']}::{c['chunk_index']}" for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"source": c["source"], "doc_title": c["doc_title"]} for c in chunks],
    )
    return len(chunks)


if __name__ == "__main__":
    n = build_index()
    print(f"indexed {n} chunks into Chroma collection '{COLLECTION_NAME}'")
