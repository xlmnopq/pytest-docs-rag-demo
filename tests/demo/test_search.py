import pytest

from demo import search
from llm_rag.retrievers.bm25 import build_bm25
from llm_rag.retrievers.hybrid import hybrid_retrieve, hybrid_then_rerank

pytestmark = pytest.mark.mocked


class Collection:
    def __init__(self):
        self.calls = []

    def query(self, *, query_texts, n_results):
        self.calls.append((query_texts, n_results))
        return {
            "ids": [["a", "b"]],
            "documents": [["temporary path", "list all markers"]],
            "metadatas": [[{}, {}]],
            "distances": [[0.2, 0.35]],
        }


class Reranker:
    def rerank(self, *, query, candidates, k):
        return candidates[::-1][:k]


@pytest.mark.parametrize("mode,candidate_k", [("hybrid", 50), ("hybrid-rerank", 25)])
def test_reuses_vector_hits_without_changing_ranked_evidence(monkeypatch, mode, candidate_k):
    index = build_bm25(
        [
            {"id": "a", "text": "temporary path"},
            {"id": "b", "text": "list all markers"},
            {"id": "c", "text": "capture output"},
        ]
    )
    collection = Collection()
    reranker = Reranker()
    monkeypatch.setattr(search, "default_reranker", lambda: reranker)
    query = "markers"
    if mode == "hybrid":
        expected = hybrid_retrieve(query, 2, Collection(), index)
    else:
        expected = hybrid_then_rerank(query, 2, Collection(), index, reranker)

    strength, chunks = search.Search(collection, index, {"a", "b", "c"}).retrieve(query, mode, 2)

    assert strength == pytest.approx(0.8)
    assert chunks == expected
    assert collection.calls == [([query], candidate_k)]
