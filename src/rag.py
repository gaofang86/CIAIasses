"""
RAG pipeline: build/load vector index, agentic query with self-checking.
Uses LlamaIndex + Anthropic Claude + local HuggingFace embeddings (free).
Each pipeline step is traced with W&B Weave (@weave.op).
"""
import os
import re
from pathlib import Path

import weave

from llama_index.core import (
    VectorStoreIndex,
    StorageContext,
    load_index_from_storage,
    Settings,
)
from llama_index.core.retrievers import VectorIndexRetriever
from llama_index.llms.anthropic import Anthropic
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

from src.ingest import load_documents

PERSIST_DIR = Path(__file__).parent.parent / "vector_store"

_index: VectorStoreIndex | None = None


def _get_settings():
    # Read API key at call time so .env loaded after import is picked up correctly
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")
    Settings.llm = Anthropic(
        model="claude-haiku-4-5-20251001",
        api_key=api_key,
        max_tokens=2048,
    )
    # embed_batch_size=64 (default 10) — significantly faster on CPU for bulk indexing
    Settings.embed_model = HuggingFaceEmbedding(
        model_name="BAAI/bge-small-en-v1.5",
        embed_batch_size=64,
    )
    Settings.chunk_size = 4000
    Settings.chunk_overlap = 400


def _compute_filings_hash() -> str:
    """MD5 hash of all filing file paths + sizes. Changes if files are added/removed/modified."""
    import hashlib
    filings_dir = Path(__file__).parent.parent / "data"
    h = hashlib.md5()
    for f in sorted(filings_dir.rglob("primary-document.html")):
        h.update(f.name.encode())
        h.update(str(f.stat().st_size).encode())
    return h.hexdigest()


def _index_is_stale() -> bool:
    """Return True if the filings have changed since the index was last built."""
    hash_file = PERSIST_DIR / "filings_hash.txt"
    if not hash_file.exists():
        return True
    return hash_file.read_text().strip() != _compute_filings_hash()


def build_index(force_rebuild: bool = False) -> VectorStoreIndex:
    global _index
    if _index is not None and not force_rebuild:
        return _index

    _get_settings()

    index_exists = PERSIST_DIR.exists() and (PERSIST_DIR / "docstore.json").exists()
    if index_exists and not force_rebuild and not _index_is_stale():
        print("Loading existing index from disk (filings unchanged)...")
        storage_ctx = StorageContext.from_defaults(persist_dir=str(PERSIST_DIR))
        _index = load_index_from_storage(storage_ctx)
    else:
        if index_exists:
            print("Filings have changed — rebuilding index...")
        else:
            print("Building index from filings...")
        docs = load_documents()
        _index = VectorStoreIndex.from_documents(docs, show_progress=True)
        _index.storage_context.persist(persist_dir=str(PERSIST_DIR))
        # Save hash so next run can detect staleness
        (PERSIST_DIR / "filings_hash.txt").write_text(_compute_filings_hash())
        print(f"Index saved to {PERSIST_DIR}")

    return _index


UNANSWERABLE_PROMPT = """You are a financial analyst assistant. Answer questions using ONLY the provided context from SEC filings.

Rules:
1. Answer based on what IS in the context — partial answers are better than refusals. Only say "I cannot find this information in the provided filings." if the context contains ZERO relevant information.
2. Every factual claim must cite its source in the format: [SOURCE: ticker filing_type period]
3. For computed metrics, show the formula and inputs explicitly.
4. If you detect conflicting figures across filings, surface the conflict explicitly rather than silently choosing one.
5. Be concise and direct. Lead with the answer, not caveats.
6. If the question asks about something genuinely outside the corpus (different company, future data, stock prices), refuse clearly.

Context:
{context}

Question: {question}

Answer:"""


@weave.op()
def _rewrite_query(question: str, llm) -> str:
    """Query rewriting: expand financial abbreviations and add context."""
    prompt = f"""Rewrite this financial question as a single concise search query for SEC 10-K/10-Q filings.
Rules:
- Output ONLY the rewritten query, nothing else — no markdown, no headers, no explanation
- Keep it under 20 words
- Expand abbreviations (MRK→Merck, LLY→Eli Lilly, JNJ→Johnson Johnson)
- Add relevant terms: MD&A, management discussion, operating income, revenue, etc.

Original: {question}
Rewritten query:"""
    resp = llm.complete(prompt)
    rewritten = resp.text.strip()
    # Strip any accidental markdown formatting
    rewritten = re.sub(r'^[#*\->\s]+', '', rewritten).strip()
    rewritten = rewritten.split('\n')[0].strip()  # take first line only
    return rewritten if len(rewritten) > 10 else question


def _programmatic_number_check(answer: str) -> dict:
    """
    Plan C: extract numbers from answer and cross-check against Layer 1 structured data.
    Catches hallucinated figures that look plausible but are wrong.
    Returns: {checked: bool, mismatches: list[str], verified_numbers: list[str]}
    """
    from src.metrics import RAW_DATA
    import re as _re

    # Extract dollar amounts like $34,124M or $34,124 million or 34,124M
    number_pattern = _re.compile(r'\$?([\d,]+(?:\.\d+)?)\s*(?:M|B|million|billion)', _re.IGNORECASE)
    matches = number_pattern.findall(answer)
    if not matches:
        return {"checked": False, "mismatches": [], "verified_numbers": []}

    # Build flat lookup: value_in_millions -> (ticker, year, field)
    lookup = {}
    for ticker, years in RAW_DATA.items():
        for year, fields in years.items():
            for field, val in fields.items():
                if isinstance(val, (int, float)) and val is not None:
                    lookup[int(val)] = (ticker, year, field)

    mismatches = []
    verified = []
    for raw in matches:
        num_str = raw.replace(",", "")
        try:
            num = float(num_str)
        except ValueError:
            continue
        # Check if number appears in answer as billions (convert to millions)
        num_m = int(num)
        num_b_as_m = int(num * 1000)

        if num_m in lookup:
            t, y, f = lookup[num_m]
            verified.append(f"{num_m}M verified as {t} {y} {f}")
        elif num_b_as_m in lookup:
            t, y, f = lookup[num_b_as_m]
            verified.append(f"{num_b_as_m}M verified as {t} {y} {f}")
        # Only flag as mismatch if number is large enough to be a financial figure,
        # not a year (2000-2030), and not in our verified data.
        elif num_m > 1000 and not (2000 <= num_m <= 2030):
            mismatches.append(
                f"{num_m}M not found in Layer 1 verified data — check source filing"
            )

    return {
        "checked": True,
        "mismatches": mismatches,
        "verified_numbers": verified,
    }


@weave.op()
def _verify_answer(question: str, answer: str, context: str) -> dict:
    """
    Two-layer self-check (Plan B+C):
    - C: Programmatic cross-check of numbers in answer against Layer 1 structured data
    - B: Result logged via Weave for tracking (no circular LLM self-check)
    Returns: {grounded, issues, programmatic_check}
    """
    prog = _programmatic_number_check(answer)

    issues_list = prog.get("mismatches", [])
    grounded = len(issues_list) == 0

    return {
        "grounded": grounded,
        "issues": "; ".join(issues_list) if issues_list else "",
        "programmatic_check": prog,
    }


def _extract_filters(question: str) -> dict:
    """
    Extract ticker and year mentions from question for metadata pre-filtering.
    Narrows search space before vector similarity — improves precision on
    specific factual queries like "JNJ 2023 revenue".
    """
    q = question.upper()
    tickers = [t for t in ["JNJ", "MRK", "LLY", "MERCK", "LILLY", "JOHNSON"] if t in q]
    # Normalize aliases
    ticker_map = {"MERCK": "MRK", "LILLY": "LLY", "JOHNSON": "JNJ"}
    tickers = list({ticker_map.get(t, t) for t in tickers})

    years = re.findall(r"\b(202[1-5])\b", question)

    return {"tickers": tickers, "years": list(set(years))}


def _prepare_query(question: str, top_k: int = 8, use_reranking: bool = False,
                   skip_rewrite: bool = False) -> tuple[str, list, str, list]:
    """
    Shared setup for both query() and query_stream():
    rewrite → metadata filter → retrieve → (optional rerank) → build context.

    use_reranking=True: retrieve top_k*3 candidates, rerank with cross-encoder,
    keep top_k. More accurate but adds ~0.5-1s latency.
    skip_rewrite=True: skip the query rewriting LLM call (saves ~1s; use for eval
    where questions are already well-formed).
    Returns: (rewritten_query, sources, context, nodes)
    """
    from llama_index.core.vector_stores import MetadataFilter, MetadataFilters, FilterOperator

    index = build_index()
    llm = Settings.llm

    rewritten = question if skip_rewrite else _rewrite_query(question, llm)

    filters_info = _extract_filters(question)

    # Detect if question needs MD&A narrative vs financial table content
    is_narrative_q = any(w in question.lower() for w in [
        "why", "how", "explain", "what drove", "what caused", "discuss",
        "describe", "what happened", "reason", "factor", "attribute"
    ])
    is_comparison = len(filters_info["tickers"]) > 1 or \
                    any(w in question.lower() for w in ["compare", "versus", "vs", "all three", "each company",
                                                         "highest", "lowest", "which company", "across companies"])

    # Over-retrieve for post-filtering — SimpleVectorStore doesn't support
    # metadata filters natively so we filter results after retrieval
    retrieval_k = top_k * 4 if is_narrative_q else (top_k * 3 if use_reranking else (top_k * 2 if is_comparison else top_k))
    retriever = VectorIndexRetriever(index=index, similarity_top_k=retrieval_k)
    all_nodes = retriever.retrieve(rewritten)

    # Post-filter: ticker
    target_tickers = filters_info["tickers"]
    if target_tickers and len(target_tickers) == 1:
        ticker_nodes = [n for n in all_nodes if n.metadata.get("ticker") == target_tickers[0]]
        nodes = ticker_nodes if len(ticker_nodes) >= 3 else all_nodes
    else:
        nodes = all_nodes

    # Post-filter: bias chunk order by question type.
    # Narrative questions → narrative chunks first (MD&A explains the "why").
    # Factual/computed questions → financial_table chunks first (numbers live in tables).
    narrative_nodes = [n for n in nodes if n.metadata.get("chunk_type") == "narrative"]
    table_nodes = [n for n in nodes if n.metadata.get("chunk_type") != "narrative"]
    if is_narrative_q:
        nodes = (narrative_nodes + table_nodes)[:retrieval_k]
    else:
        nodes = (table_nodes + narrative_nodes)[:retrieval_k]

    if use_reranking and nodes:
        try:
            from llama_index.postprocessor.sbert_rerank import SentenceTransformerRerank
            reranker = SentenceTransformerRerank(
                model="cross-encoder/ms-marco-MiniLM-L-2-v2",  # lightweight, ~67MB
                top_n=top_k,
            )
            from llama_index.core.schema import QueryBundle
            nodes = reranker.postprocess_nodes(nodes, query_bundle=QueryBundle(query_str=rewritten))
        except Exception as e:
            print(f"Reranking failed, falling back to vector-only: {e}")

    sources = []
    seen = set()
    context_parts = []
    for node in nodes:
        meta = node.metadata
        src = meta.get("source", "unknown")
        if src not in seen:
            sources.append({
                "source": src,
                "ticker": meta.get("ticker"),
                "filing_type": meta.get("filing_type"),
                "period": meta.get("period"),
                "url": meta.get("source_url", ""),
                "score": round(node.score or 0, 3),
            })
            seen.add(src)
        context_parts.append(f"[{src}]\n{node.text}")

    context = "\n\n---\n\n".join(context_parts)
    return rewritten, sources[:5], context, nodes


@weave.op()
def query(question: str, top_k: int = 8, use_reranking: bool = False,
          skip_rewrite: bool = False, max_tokens: int = 2048) -> dict:
    """
    Agentic RAG query (non-streaming). Used by eval and Material Changes.
    use_reranking=True adds cross-encoder reranking (~0.5-1s extra latency).
    skip_rewrite=True skips query rewriting LLM call (faster; use for eval).
    max_tokens controls generation length (default 2048; use 768 for eval).
    Returns: {answer, sources, rewritten_query, verification}
    """
    rewritten, sources, context, nodes = _prepare_query(question, top_k, use_reranking,
                                                        skip_rewrite=skip_rewrite)

    if not nodes:
        return {
            "answer": "I cannot find this information in the provided filings.",
            "sources": [],
            "rewritten_query": rewritten,
            "verification": {"grounded": True, "issues": "No relevant chunks found."},
        }

    prompt = UNANSWERABLE_PROMPT.format(context=context, question=question)
    response = Settings.llm.complete(prompt, max_tokens=max_tokens)
    answer = response.text.strip()
    verification = _verify_answer(question, answer, context)

    return {
        "answer": answer,
        "sources": sources,
        "rewritten_query": rewritten,
        "verification": verification,
    }


def query_stream(question: str, top_k: int = 8, use_reranking: bool = False):
    """
    Streaming version for the RAG Q&A UI.
    Yields: status strings (prefixed "STATUS:") then token strings, then a final
            "META:" JSON line with sources/rewritten_query/verification.
    """
    import json as _json

    status = "Rewriting query and retrieving documents…"
    if use_reranking:
        status += " (reranking enabled)"
    yield f"STATUS: {status}"

    rewritten, sources, context, nodes = _prepare_query(question, top_k, use_reranking)

    if not nodes:
        yield "STATUS: done"
        yield "I cannot find this information in the provided filings."
        yield f"META:{_json.dumps({'sources': [], 'rewritten_query': rewritten, 'verification': {}})}"
        return

    yield f"STATUS: Found {len(nodes)} relevant chunks — generating answer…"

    prompt = UNANSWERABLE_PROMPT.format(context=context, question=question)
    full_answer = []

    for chunk in Settings.llm.stream_complete(prompt):
        delta = chunk.delta
        if delta:
            full_answer.append(delta)
            yield delta

    answer = "".join(full_answer).strip()
    verification = _verify_answer(question, answer, context)

    yield f"META:{_json.dumps({'sources': sources, 'rewritten_query': rewritten, 'verification': verification})}"
