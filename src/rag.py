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
7. LAYER 1 VERIFIED DATA blocks (if present) contain hand-verified figures — treat them as AUTHORITATIVE GROUND TRUTH. If any other filing excerpt conflicts with Layer 1, ALWAYS use the Layer 1 figure and note the conflict. Do not substitute figures from other filing years or as-reported columns.

Context:
{context}

Question: {question}

Answer:"""


def _build_layer1_context(question: str, tickers: list, years: list) -> str:
    """
    Layer 1 augmentation: inject verified structured data directly into RAG context.
    This bypasses embedding retrieval weakness for factual/computed questions.
    Covers: specific company/year queries AND cross-company comparison queries.
    """
    from src.metrics import RAW_DATA

    FIELD_LABELS = {
        "revenue": "Total Revenue",
        "gross_profit": "Gross Profit",
        "operating_income": "Operating Income",
        "net_income": "Net Income",
        "r_and_d": "R&D Expense",
        "sga": "SG&A / Marketing Expense",
        "interest_expense": "Interest Expense",
        "total_debt": "Total Debt",
        "total_equity": "Total Shareholders' Equity",
        "cfo": "Cash Flow from Operations (CFO)",
        "capex": "Capital Expenditures (Capex)",
    }

    # Determine which tickers to include:
    # - If specific tickers extracted → use those
    # - If no tickers but years present → include all (comparison question)
    target_tickers = tickers if tickers else (list(RAW_DATA.keys()) if years else [])

    # Detect CAGR / multi-year range: "from 2021 to 2024", "2021-2024", "2021 through 2024",
    # "fiscal year 2021 to fiscal year 2024", etc. Allow up to 40 chars between years.
    import re as _re
    range_match = _re.search(r'\b(202[1-5])\b.{1,40}\b(202[1-5])\b', question)
    if range_match:
        y1, y2 = int(range_match.group(1)), int(range_match.group(2))
        year_ints = sorted({y1, y2})
    else:
        year_ints = [int(y) for y in years] if years else []

    if not target_tickers or not year_ints:
        return ""

    parts = []
    for ticker in target_tickers:
        if ticker not in RAW_DATA:
            continue
        for yr in year_ints:
            if yr not in RAW_DATA[ticker]:
                continue
            d = RAW_DATA[ticker][yr]
            fcf = d["cfo"] - d["capex"]
            gross_margin = round(d["gross_profit"] / d["revenue"] * 100, 2) if d["revenue"] else None
            op_margin = round(d["operating_income"] / d["revenue"] * 100, 2) if d.get("operating_income") and d["revenue"] else None
            net_margin = round(d["net_income"] / d["revenue"] * 100, 2) if d["revenue"] else None
            de_ratio = round(d["total_debt"] / d["total_equity"], 2) if d.get("total_equity") else None

            # JNJ FY2021/2022: add explicit restatement warning to prevent model from
            # preferring as-reported figures (incl. Kenvue) from later comparative columns.
            jnj_restatement_note = (
                "\n  ⚠️  RESTATEMENT NOTE: JNJ FY2021/2022 figures are on CONTINUING-OPERATIONS basis"
                " (Kenvue excluded). As-reported figures from FY2024/2025 10-K comparative columns"
                " are HIGHER and WRONG for comparability — do not use them."
                if ticker == "JNJ" and yr in (2021, 2022) else ""
            )
            lines = [f"[LAYER 1 VERIFIED DATA — {ticker} FY{yr}]{jnj_restatement_note}"]
            for field, label in FIELD_LABELS.items():
                val = d.get(field)
                if val is not None:
                    lines.append(f"  {label}: ${val:,}M")
                else:
                    # Explicitly mark unavailable fields so the model doesn't hallucinate them
                    lines.append(f"  {label}: NOT AVAILABLE in verified data — do not estimate")
            lines.append(f"  Free Cash Flow (CFO - Capex): ${d['cfo']:,}M - ${d['capex']:,}M = ${fcf:,}M")
            if gross_margin is not None:
                lines.append(f"  Gross Margin: {gross_margin}% (${d['gross_profit']:,}M / ${d['revenue']:,}M)")
            if op_margin is not None:
                lines.append(f"  Operating Margin: {op_margin}% (${d['operating_income']:,}M / ${d['revenue']:,}M)")
            if net_margin is not None:
                lines.append(f"  Net Margin: {net_margin}%")
            if de_ratio is not None:
                lines.append(f"  Debt-to-Equity Ratio: {de_ratio}x (${d['total_debt']:,}M debt / ${d['total_equity']:,}M equity)")
            lines.append(f"  Source: {d['source']}")
            parts.append("\n".join(lines))

    # If multi-year, also compute CAGR for each ticker
    if len(year_ints) == 2:
        y0, yn = year_ints[0], year_ints[1]
        n = yn - y0
        cagr_lines = [f"[LAYER 1 VERIFIED — Revenue CAGR FY{y0}→FY{yn}]"]
        for ticker in target_tickers:
            if ticker not in RAW_DATA:
                continue
            d0 = RAW_DATA[ticker].get(y0)
            dn = RAW_DATA[ticker].get(yn)
            if d0 and dn and d0["revenue"] and dn["revenue"]:
                cagr = ((dn["revenue"] / d0["revenue"]) ** (1 / n) - 1) * 100
                cagr_lines.append(
                    f"  {ticker}: {cagr:.1f}% CAGR "
                    f"(${d0['revenue']:,}M in {y0} → ${dn['revenue']:,}M in {yn}, {n} years)"
                )
        if len(cagr_lines) > 1:
            parts.append("\n".join(cagr_lines))

    return "\n\n".join(parts)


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


def _build_derived_lookup() -> dict:
    """
    Build lookup for BOTH raw RAW_DATA fields AND derived metrics
    (FCF, gross_margin, op_margin, net_margin, D/E ratio).
    Returns two dicts:
      dollar_lookup: int(millions) -> label
      pct_lookup:    round(pct, 1) -> label   (e.g. 73.6 -> "MRK 2022 gross_margin")
    """
    from src.metrics import RAW_DATA

    dollar_lookup: dict[int, str] = {}
    pct_lookup: dict[float, str] = {}

    for ticker, years in RAW_DATA.items():
        for year, d in years.items():
            tag = f"{ticker} {year}"
            # Raw dollar fields
            for field, val in d.items():
                if isinstance(val, (int, float)) and val is not None and field != "source":
                    dollar_lookup[int(val)] = f"{tag} {field}"

            rev = d.get("revenue")
            gp  = d.get("gross_profit")
            oi  = d.get("operating_income")
            ni  = d.get("net_income")
            cfo = d.get("cfo")
            cap = d.get("capex")
            dbt = d.get("total_debt")
            eq  = d.get("total_equity")

            # Derived dollar: FCF
            if cfo is not None and cap is not None:
                fcf = cfo - cap
                dollar_lookup[int(fcf)] = f"{tag} free_cash_flow"

            # Derived percentages (stored at 1 decimal precision)
            if rev:
                if gp  is not None: pct_lookup[round(gp  / rev * 100, 1)] = f"{tag} gross_margin"
                if oi  is not None: pct_lookup[round(oi  / rev * 100, 1)] = f"{tag} op_margin"
                if ni  is not None: pct_lookup[round(ni  / rev * 100, 1)] = f"{tag} net_margin"
            if eq and eq > 0 and dbt is not None:
                pct_lookup[round(dbt / eq, 1)] = f"{tag} de_ratio"   # stored as x.x for ratio check

    return dollar_lookup, pct_lookup


def _programmatic_number_check(answer: str) -> dict:
    """
    Cross-check dollar amounts AND percentages in the answer against Layer 1 data.
    Covers raw fields + derived metrics (FCF, margins, D/E ratio).
    Returns: {checked: bool, mismatches: list[str], verified_numbers: list[str]}
    """
    import re as _re

    dollar_lookup, pct_lookup = _build_derived_lookup()

    # Dollar amounts: $34,124M / $34.1 billion / 34,124 million
    dollar_pattern = _re.compile(r'\$?([\d,]+(?:\.\d+)?)\s*(?:M|B|million|billion)', _re.IGNORECASE)
    # Percentages: 73.6% or 73.61%
    pct_pattern = _re.compile(r'\b([\d]+\.[\d]{1,2})%')
    # Ratios like 2.81x
    ratio_pattern = _re.compile(r'\b([\d]+\.[\d]{1,2})x\b')

    dollar_matches = dollar_pattern.findall(answer)
    pct_matches    = pct_pattern.findall(answer)
    ratio_matches  = ratio_pattern.findall(answer)

    if not dollar_matches and not pct_matches and not ratio_matches:
        return {"checked": False, "mismatches": [], "verified_numbers": []}

    mismatches = []
    verified   = []

    # --- Dollar check ---
    for raw in dollar_matches:
        num_str = raw.replace(",", "")
        try:
            num = float(num_str)
        except ValueError:
            continue
        num_m     = int(num)
        num_b_as_m = int(num * 1000)

        if num_m in dollar_lookup:
            verified.append(f"${num_m}M → {dollar_lookup[num_m]}")
        elif num_b_as_m in dollar_lookup:
            verified.append(f"${num_b_as_m}M → {dollar_lookup[num_b_as_m]}")
        elif num_m > 1000 and not (2000 <= num_m <= 2030):
            mismatches.append(f"${num_m}M not found in Layer 1 verified data")

    # --- Percentage check (margins) ---
    for raw in pct_matches:
        try:
            pct = round(float(raw), 1)
        except ValueError:
            continue
        # Allow ±0.1pp tolerance for rounding differences
        candidates = [pct, round(pct + 0.1, 1), round(pct - 0.1, 1)]
        if any(c in pct_lookup for c in candidates):
            match_key = next(c for c in candidates if c in pct_lookup)
            verified.append(f"{pct}% → {pct_lookup[match_key]}")
        # Don't flag unknown percentages — too many valid derived values not in lookup
        # (e.g. CAGR, YoY growth). Only flag obvious outliers if needed.

    # --- Ratio check (D/E) ---
    for raw in ratio_matches:
        try:
            ratio = round(float(raw), 1)
        except ValueError:
            continue
        candidates = [ratio, round(ratio + 0.1, 1), round(ratio - 0.1, 1)]
        if any(c in pct_lookup for c in candidates):
            match_key = next(c for c in candidates if c in pct_lookup)
            verified.append(f"{ratio}x → {pct_lookup[match_key]}")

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

    # Layer 1 augmentation: prepend verified structured data for specific company/year queries.
    # This fixes retrieval failures where embedding similarity misses the right chunk.
    # When Layer 1 is injected, trim RAG context to avoid ballooning total prompt size:
    # Layer 1 already contains the ground-truth numbers, so extra RAG chunks add noise.
    layer1_ctx = _build_layer1_context(question, filters_info["tickers"], filters_info["years"])
    if layer1_ctx:
        # Keep only top-4 RAG chunks when Layer 1 is present (vs full retrieval_k)
        trimmed_parts = context_parts[:4]
        context = layer1_ctx + "\n\n---\n\n" + "\n\n---\n\n".join(trimmed_parts)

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
