import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from llm_rag.providers.base import Provider
from llm_rag.providers.ollama import OllamaError, OllamaProvider

from .qa import AskRequest, QuestionAnswering
from .search import RETRIEVERS, Search

logger = logging.getLogger(__name__)
WEB = Path(__file__).with_name("web")
INDEX_DIRECTORY = Path(__file__).resolve().parents[1] / ".chroma"
DEFAULTS = {"retriever": "hybrid", "top_k": 3, "gate": False, "min_score": 0.35}
CORPUS = {"pages": 12, "topic": "pytest 官方文档"}
GATE_CAVEAT = "门控可提前拦截低相似度问题。同话题但缺少答案的问题仍需证据审核。"
ERRORS = {
    "BAD_REQUEST": (422, "请输入 1 至 1000 个字符，并检查检索方式、Top-K 和阈值。"),
    "INDEX_NOT_FOUND": (503, "文档索引不可用。请构建索引并确认嵌入模型已缓存，再重启 Demo。"),
    "OLLAMA_UNAVAILABLE": (503, "模型服务不可用。请确认 Ollama 已启动且已下载 llama3.2。"),
    "TIMEOUT": (504, "模型响应超时。请稍后重试，或减少检索片段数量。"),
    "INTERNAL_ERROR": (500, "问答处理失败。请查看服务端日志后重试。"),
}


def _error(code: str) -> dict:
    return {"status": "error", "citations": [], "error": {"code": code, "message": ERRORS[code][1]}}


def create_app(
    index_directory: Path = INDEX_DIRECTORY,
    *,
    search: Search | None = None,
    provider: Provider | None = None,
    reviewer: Provider | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            index = (
                search
                if search is not None
                else await asyncio.to_thread(Search.open, index_directory)
            )
        except Exception:
            logger.exception("Unable to load the document index at %s", index_directory)
            app.state.qa = None
        else:
            app.state.qa = QuestionAnswering(
                index, provider or OllamaProvider(), reviewer or OllamaProvider(temperature=0.0)
            )
        yield

    app = FastAPI(title="pytest 文档问答助手", version="1.0.0", lifespan=lifespan)
    app.mount("/assets", StaticFiles(directory=WEB), name="assets")

    @app.exception_handler(RequestValidationError)
    async def bad_request(_request, _exc):
        return JSONResponse(_error("BAD_REQUEST"), status_code=422)

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(WEB / "index.html")

    @app.get("/api/health")
    async def health():
        qa = app.state.qa
        return {
            "index_ready": qa is not None,
            "model_configured": "llama3.2 @ http://localhost:11434",
            "corpus_pages": CORPUS["pages"],
            "chunk_count": len(qa.search.known_ids) if qa else 0,
            "supported_retrievers": RETRIEVERS,
        }

    @app.get("/api/meta")
    async def meta():
        return {
            "app": app.title,
            "version": app.version,
            "corpus": CORPUS,
            "defaults": DEFAULTS,
            "supported_retrievers": RETRIEVERS,
            "gate_caveat": GATE_CAVEAT,
        }

    async def events(request: AskRequest) -> AsyncIterator[dict]:
        qa = app.state.qa
        if qa is None:
            yield {"type": "result", "data": _error("INDEX_NOT_FOUND")}
            return
        try:
            async for event in qa.run(request):
                yield event
        except OllamaError as exc:
            logger.warning("Ollama call failed", exc_info=True)
            code = (
                "TIMEOUT"
                if isinstance(exc.__cause__, httpx.TimeoutException)
                else "OLLAMA_UNAVAILABLE"
            )
            yield {"type": "result", "data": _error(code)}
        except Exception:
            logger.exception("Question answering failed")
            yield {"type": "result", "data": _error("INTERNAL_ERROR")}

    @app.post("/api/ask")
    async def ask(request: AskRequest):
        async for event in events(request):
            if event["type"] == "result":
                result = event["data"]
                if result["status"] == "error":
                    return JSONResponse(result, status_code=ERRORS[result["error"]["code"]][0])
                return result

    @app.post("/api/ask/stream")
    async def stream(request: AskRequest):
        async def lines():
            async for event in events(request):
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(
            lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
        )

    return app
