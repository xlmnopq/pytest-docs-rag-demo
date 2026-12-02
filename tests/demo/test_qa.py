import json

import httpx
import pytest
from fastapi.testclient import TestClient

from demo.app import create_app
from llm_rag.retrievers.vector import RetrievedChunk

pytestmark = pytest.mark.mocked
ENDPOINT = "http://localhost:11434/api/generate"
CID = "getting-started::create-your-first-test::0"
OTHER = "how-to__mark::registering-marks::0"
FAKE = "unindexed::made-up::0"
ANSWER = f"Put an assertion in test_answer and run pytest. [{CID}]"


class Corpus:
    def __init__(self):
        self.chunks = [
            RetrievedChunk(
                CID, "Run pytest to discover test_answer.", 0.032, "start.rst", "First test"
            )
        ]
        self.known_ids = {CID, OTHER}
        self.strength = 0.73
        self.calls = []

    def retrieve(self, query, mode, top_k):
        self.calls.append((query, mode, top_k))
        return self.strength, self.chunks[:top_k]


@pytest.fixture
def corpus():
    return Corpus()


@pytest.fixture
def client(corpus):
    with TestClient(create_app(search=corpus)) as client:
        yield client


def _replies(mock, *texts):
    return mock.post(ENDPOINT).mock(
        side_effect=[httpx.Response(200, json={"response": t}) for t in texts]
    )


def test_page_assets_and_meta(client):
    assert "pytest 文档问答助手" in client.get("/").text
    assert client.get("/assets/app.js").is_success
    assert client.get("/api/health").json()["index_ready"]
    assert client.get("/api/meta").json()["defaults"]["retriever"] == "hybrid"


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "  "},
        {"query": 123},
        {"query": "x", "top_k": 11},
        {"query": "x", "min_score": -1},
        {"query": "x", "retriever": "none"},
    ],
)
def test_bad_input(client, corpus, payload):
    response = client.post("/api/ask", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "BAD_REQUEST"
    assert not corpus.calls


def test_missing_index_keeps_page_available(tmp_path):
    with TestClient(create_app(tmp_path / "missing")) as client:
        assert client.get("/").is_success
        assert not client.get("/api/health").json()["index_ready"]
        response = client.post("/api/ask", json={"query": "pytest?"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "INDEX_NOT_FOUND"


def test_answer_links_to_evidence_and_emits_real_stages(client, corpus, respx_mock):
    route = _replies(respx_mock, ANSWER, "SUPPORTED")
    response = client.post(
        "/api/ask/stream", json={"query": " first test? ", "retriever": "vector", "top_k": 1}
    )
    events = [json.loads(line) for line in response.text.splitlines()]
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert [event["stage"] for event in events[:-1]] == ["retrieving", "generating", "reviewing"]
    result = events[-1]["data"]
    assert result["status"] == "answered"
    assert result["citations"][0]["id"] == result["evidence"][0]["id"] == CID
    assert result["citations"][0]["text"] == corpus.chunks[0].text
    assert corpus.calls == [("first test?", "vector", 1)]
    assert route.call_count == result["diagnostics"]["model_calls"] == 2
    assert corpus.chunks[0].text in json.loads(route.calls.last.request.content)["prompt"]


def test_gate_bypasses_model(client, corpus, respx_mock):
    corpus.strength = 0.146
    route = respx_mock.post(ENDPOINT)
    result = client.post("/api/ask", json={"query": "cake?", "gate": True}).json()
    assert result["status"] == "gate_rejected"
    assert result["citations"] == []
    assert result["diagnostics"]["model_calls"] == route.call_count == 0


def test_gate_off_still_checks_evidence(client, corpus, respx_mock):
    corpus.strength = 0.146
    _replies(respx_mock, ANSWER, "UNSUPPORTED")
    result = client.post("/api/ask", json={"query": "cake?"}).json()
    assert result["status"] == "refused"
    assert result["citations"] == []
    assert result["diagnostics"]["review"] == "unsupported"


def test_near_miss_passes_gate_but_not_review(client, respx_mock):
    _replies(respx_mock, ANSWER, "UNSUPPORTED")
    result = client.post(
        "/api/ask", json={"query": "Compare pytest and unittest", "gate": True}
    ).json()
    assert result["status"] == "refused"
    assert not result["diagnostics"]["gate_applied"]
    assert result["diagnostics"]["review"] == "unsupported"
    assert result["citations"] == []


def test_empty_evidence_refuses_without_model(client, corpus, respx_mock):
    corpus.chunks.clear()
    route = respx_mock.post(ENDPOINT)
    result = client.post("/api/ask", json={"query": "pytest?"}).json()
    assert result["status"] == "refused"
    assert not result["citations"] and not result["evidence"]
    assert route.call_count == 0


def test_retry_tracks_invalid_ids_even_after_repair(client, respx_mock):
    _replies(respx_mock, f"Bad sources [{FAKE}, {OTHER}]", ANSWER, "SUPPORTED")
    result = client.post("/api/ask", json={"query": "first test?"}).json()
    assert result["status"] == "answered"
    assert [item["id"] for item in result["citations"]] == [CID]
    assert result["diagnostics"]["repair"] == "citation_retry"
    assert result["diagnostics"]["hallucinated_citations"] == [FAKE]
    assert result["diagnostics"]["out_of_context_citations"] == [FAKE, OTHER]


def test_repeated_invalid_citations_refuse(client, respx_mock):
    _replies(respx_mock, f"Bad source [{FAKE}]", f"Still bad [{FAKE}]")
    result = client.post("/api/ask", json={"query": "first test?"}).json()
    assert result["status"] == "refused"
    assert result["citations"] == []


def test_review_completes_single_supported_missing_citation(client, respx_mock):
    _replies(respx_mock, "Run pytest to discover test_answer. Keep [0] literal.", "SUPPORTED")
    result = client.post("/api/ask", json={"query": "first test?"}).json()
    assert result["status"] == "answered"
    assert f"[{CID}]" in result["answer"] and "[0]" in result["answer"]
    assert result["diagnostics"]["repair"] == "citation_completion"
    assert result["diagnostics"]["hallucinated_citations"] == []


def test_refusal_with_raw_citation_has_no_public_citation(client, respx_mock):
    _replies(respx_mock, f"I don't know based on the provided context. [{CID}]")
    result = client.post("/api/ask", json={"query": "first test?"}).json()
    assert result["status"] == "refused"
    assert "[" not in result["answer"] and result["citations"] == []
    assert result["diagnostics"]["raw_citations"] == [CID]


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (httpx.ConnectError("connection refused"), 503, "OLLAMA_UNAVAILABLE"),
        (httpx.ReadTimeout("slow model"), 504, "TIMEOUT"),
    ],
)
def test_ollama_failure_is_structured(client, respx_mock, failure, status, code):
    respx_mock.post(ENDPOINT).mock(side_effect=failure)
    response = client.post("/api/ask", json={"query": "first test?"})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "Traceback" not in response.text
