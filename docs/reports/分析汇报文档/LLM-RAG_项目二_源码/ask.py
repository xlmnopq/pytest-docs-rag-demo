#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ask.py - llm-rag 交互式提问脚本

这个项目（sbezjak/llm-rag）本身没有命令行提问入口：pyproject.toml
没有 [project.scripts]，README Quickstart 只有语料抓取、索引构建和
pytest。本脚本放在仓库根目录，直接复用项目的公开 API
（OllamaProvider / generate_answer / vector|bm25|hybrid|rerank），
补一个可交互提问的入口，并支持三案例演示：

  案例 A（知识库内问题）：
      uv run python ask.py "pytest fixture 的作用是什么？"
      -> 检索证据 -> 生成回答 -> 引用正确来源

  案例 B（知识库外问题 / 拒答）：
      uv run python ask.py "How to bake a cake?" --diagnose
      -> 复现 ooc-004 类 Bug：库外问题仍带 [chunk-id] 引用
      修复演示：加 --gate（证据不足时直接拒答，不调用 LLM）

  案例 C（幻觉引用）：跑项目现成测试
      uv run pytest tests/hallucination/test_hallucination.py -k ooc-002 -v

前置条件（README Quickstart，一次性）：
  uv sync
  ollama pull llama3.2
  uv run python -m llm_rag.scripts.fetch_corpus
  uv run python -m llm_rag.scripts.build_index
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

import chromadb
from chromadb.utils import embedding_functions

from llm_rag.providers.ollama import OllamaProvider
from llm_rag.generators.generate import generate_answer, parse_all_citations
from llm_rag.retrievers.bm25 import build_bm25, bm25_retrieve
from llm_rag.retrievers.hybrid import hybrid_retrieve, hybrid_then_rerank
from llm_rag.retrievers.reranker import default_reranker
from llm_rag.retrievers.vector import vector_retrieve

COLLECTION = "pytest_docs"
CHROMA_DIR = ".chroma"
EMBED_MODEL = "all-MiniLM-L6-v2"
DEFAULT_K = 3
DEFAULT_MIN_SCORE = 0.35


def _load_index():
    """打开本地 Chroma 索引，并用同一批 chunk 构建 BM25 索引。

    BM25 需要全量语料，这里从 Chroma 集合里一次性拉出全部
    (id, text, source, section)，与 build_index 的落库数据同源。
    """
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL)
    collection = client.get_collection(name=COLLECTION, embedding_function=ef)

    data = collection.get()  # {"ids": [...], "documents": [...], "metadatas": [...]}
    chunk_dicts = [
        {
            "id": cid,
            "text": doc,
            "source": (meta or {}).get("source", ""),
            "section": (meta or {}).get("section", ""),
        }
        for cid, doc, meta in zip(data["ids"], data["documents"], data["metadatas"])
    ]
    bm25_index = build_bm25(chunk_dicts)
    return collection, bm25_index


def _retrieve(query, retriever, k, collection, bm25_index):
    """按所选检索器返回 top-k 证据，与项目 retrieval 模块一一对应。"""
    if retriever == "vector":
        return vector_retrieve(query, k, collection)
    if retriever == "bm25":
        return bm25_retrieve(query, k, bm25_index)
    if retriever == "hybrid":
        return hybrid_retrieve(query, k, collection, bm25_index)
    if retriever == "hybrid-rerank":
        return hybrid_then_rerank(query, k, collection, bm25_index, default_reranker())
    raise ValueError(f"unknown retriever: {retriever}")


def _print_evidence(chunks):
    print("---- retrieved evidence (top-%d) ----" % len(chunks))
    for i, c in enumerate(chunks, start=1):
        snippet = " ".join(c.text.split())[:100]
        print("[%d] score=%.4f  id=%s  source=%s" % (i, c.score, c.id, c.source))
        print("     %s" % snippet)
    if not chunks:
        print("     (empty)")


async def run_ask(
    query: str,
    retriever: str,
    k: int,
    provider: OllamaProvider,
    collection,
    bm25_index,
    gate: bool,
    min_score: float,
    diagnose: bool,
) -> None:
    """跑一次完整问答：检索 -> (证据门控) -> 生成 -> 引用分析。"""
    print("Q: %s" % query)

    # 证据强度探针：用向量相似度判断"知识库内/外"（0~1，越大越相关）。
    # 向量分数与 BM25/RRF/rerank 不同量纲，故门控与诊断统一用它。
    probe = vector_retrieve(query, 1, collection)
    top_score = probe[0].score if probe else 0.0
    in_corpus = top_score >= min_score

    chunks = _retrieve(query, retriever, k, collection, bm25_index)
    _print_evidence(chunks)
    print(
        "evidence strength: vector top-1 score = %.4f (>= %.2f means in-corpus)"
        % (top_score, min_score)
    )

    # 证据门控（案例 B 修复演示）：无可靠证据 -> 不调用 LLM，直接拒答
    if gate and not in_corpus:
        answer = "I don't know based on the provided context."
        cited: list[str] = []
        print("---- evidence gate: no reliable evidence, refusing WITHOUT calling the LLM ----")
    else:
        result = await generate_answer(query, chunks, provider)
        answer = result.answer
        cited = result.cited_chunk_ids

    print("---- answer ----")
    print(answer)
    print("---- citations (parse_citations, filtered) ----")
    print(cited)

    if diagnose:
        raw = parse_all_citations(answer)  # 未过滤，含模型写的全部 [..]
        known = {c.id for c in chunks}  # 本次证据中的合法 id
        hallucinated = [cid for cid in raw if cid not in known]
        print("---- diagnose: refusal / hallucination check ----")
        print("raw bracketed ids (parse_all_citations, unfiltered): %s" % raw)
        print("hallucinated ids (cited but NOT in evidence): %s" % hallucinated)
        if not in_corpus and raw:
            print(
                "verdict: OUT-OF-CORPUS question; refusal must cite nothing, "
                "got %d id(s) -> reproduces ooc-004-like bug" % len(raw)
            )
        elif hallucinated:
            print(
                "verdict: model cited id(s) not in evidence -> hallucinated citation "
                "(ooc-002-like signal)"
            )
        elif not in_corpus:
            print("verdict: OUT-OF-CORPUS question, refused with zero citations -> OK")
        else:
            print("verdict: in-corpus question, citations traceable -> OK")


async def interactive(provider, collection, bm25_index, retriever, k, gate, min_score, diagnose):
    print("interactive mode. type 'exit' / 'quit' / 'q' to leave.\n")
    while True:
        try:
            query = input("Q: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not query or query.lower() in ("exit", "quit", "q"):
            break
        try:
            await run_ask(
                query, retriever, k, provider, collection, bm25_index, gate, min_score, diagnose
            )
        except Exception as exc:  # noqa: BLE001 - 交互模式不因单次失败退出
            print("ERROR: %r" % exc)
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="llm-rag interactive ask (no official CLI in the repo).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "query", nargs="?", default=None, help="single question; omit to enter interactive mode"
    )
    parser.add_argument(
        "--retriever",
        choices=["vector", "bm25", "hybrid", "hybrid-rerank"],
        default="hybrid",
        help="retriever to use",
    )
    parser.add_argument("--top-k", type=int, default=DEFAULT_K, help="evidence chunks to feed")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="evidence gate: refuse without calling the LLM when evidence is weak",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=DEFAULT_MIN_SCORE,
        help="vector similarity threshold for in-corpus judgement",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="print refusal / hallucinated-citation diagnostics (case B)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show llm_rag INFO logs (prompt/response evidence)"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        collection, bm25_index = _load_index()
    except Exception as exc:  # noqa: BLE001
        print("cannot open local Chroma index: %r" % exc)
        print("run once first:")
        print("  uv run python -m llm_rag.scripts.fetch_corpus")
        print("  uv run python -m llm_rag.scripts.build_index")
        sys.exit(1)

    provider = OllamaProvider()  # llama3.2 @ localhost:11434, temperature 0.2

    if args.query:
        asyncio.run(
            run_ask(
                args.query,
                args.retriever,
                args.top_k,
                provider,
                collection,
                bm25_index,
                args.gate,
                args.min_score,
                args.diagnose,
            )
        )
    else:
        asyncio.run(
            interactive(
                provider,
                collection,
                bm25_index,
                args.retriever,
                args.top_k,
                args.gate,
                args.min_score,
                args.diagnose,
            )
        )


if __name__ == "__main__":
    main()
# （注：内容由AI生成）
