from pathlib import Path
from threading import Lock
from typing import Literal

from llm_rag.retrievers.bm25 import BM25Index, bm25_retrieve, build_bm25
from llm_rag.retrievers.hybrid import (
    HYBRID_CANDIDATES,
    RERANK_CANDIDATES,
    hybrid_retrieve,
    hybrid_then_rerank,
)
from llm_rag.retrievers.reranker import default_reranker
from llm_rag.retrievers.vector import RetrievedChunk, vector_retrieve

Retriever = Literal["vector", "bm25", "hybrid", "hybrid-rerank"]
RETRIEVERS = ("vector", "bm25", "hybrid", "hybrid-rerank")
VECTOR_CANDIDATES = {"bm25": 1, "hybrid": HYBRID_CANDIDATES, "hybrid-rerank": RERANK_CANDIDATES}


class Search:
    def __init__(self, collection, bm25: BM25Index, known_ids: set[str]):
        self.collection = collection
        self.bm25 = bm25
        self.known_ids = known_ids
        self.lock = Lock()

    @classmethod
    def open(cls, directory: Path) -> "Search":
        if not (directory / "chroma.sqlite3").is_file():
            raise FileNotFoundError(directory)

        import chromadb
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

        from llm_rag.scripts.build_index import COLLECTION, EMBED_MODEL

        client = chromadb.PersistentClient(path=str(directory.resolve()))
        collection = client.get_collection(
            COLLECTION, embedding_function=SentenceTransformerEmbeddingFunction(EMBED_MODEL)
        )
        data = collection.get()
        if not data["ids"]:
            raise ValueError("The document index is empty")
        chunks = [
            {
                "id": cid,
                "text": text,
                "source": (meta or {}).get("source", ""),
                "section": (meta or {}).get("section", ""),
            }
            for cid, text, meta in zip(
                data["ids"], data["documents"], data["metadatas"], strict=True
            )
        ]
        return cls(collection, build_bm25(chunks), set(data["ids"]))

    def retrieve(
        self, query: str, mode: Retriever, top_k: int
    ) -> tuple[float, list[RetrievedChunk]]:
        # Serialize access to the shared embedding model and lazy reranker.
        with self.lock:
            vector = vector_retrieve(query, VECTOR_CANDIDATES.get(mode, top_k), self.collection)
            strength = vector[0].score if vector else 0.0
            if mode == "vector":
                chunks = vector
            elif mode == "bm25":
                chunks = bm25_retrieve(query, top_k, self.bm25)
            elif mode == "hybrid":
                chunks = hybrid_retrieve(
                    query, top_k, self.collection, self.bm25, vector_hits=vector
                )
            else:
                chunks = hybrid_then_rerank(
                    query,
                    top_k,
                    self.collection,
                    self.bm25,
                    default_reranker(),
                    vector_hits=vector,
                )
        return strength, chunks
