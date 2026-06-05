# Pharma Financial Analysis Dashboard
**Companies:** Johnson & Johnson (JNJ) · Merck (MRK) · Eli Lilly (LLY)  
**Data:** SEC EDGAR 10-K and 10-Q filings, FY2021–FY2025

## Setup

```bash
pip install -r requirements.txt

# Copy and fill in your API key:
cp .env.example .env
# Edit .env: set ANTHROPIC_API_KEY=sk-ant-...
#            set WANDB_API_KEY=...  (optional, only for Weave evaluation)

streamlit run app.py
```

Opens at `http://localhost:8501`. The `vector_store/` directory is included — index loads from disk in ~3 seconds. No rebuild needed.

## Document Sources

All filings downloaded from [SEC EDGAR](https://www.sec.gov/cgi-bin/browse-edgar) via `sec-edgar-downloader`. Only FY2021–FY2025 filings are ingested; the scope filter in `ingest.py` can be adjusted to extend coverage.

| Company | CIK | 10-K filings | 10-Q filings |
|---------|-----|-------------|-------------|
| Johnson & Johnson | 200406 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |
| Merck | 310158 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |
| Eli Lilly | 59478 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |

**Quarterly coverage notes:**
- Q1/Q2 2023 not downloaded (downloader limit was 8; increase to 14 and re-run `src/download_filings.py` to fill this gap).
- Q4 is always derived (Annual − Q1+Q2+Q3) — companies file 10-K not a Q4 10-Q. Flagged as "DERIVED" in the UI.

## Architecture

```
app.py                      — Streamlit UI (5 pages), pre-warms RAG index on startup
src/
  ingest.py                 — HTML parsing, inline XBRL stripping, 4000-char chunking,
                              chunk_type tagging (narrative vs financial_table),
                              FY2021-2024 scope filter
  rag.py                    — LlamaIndex RAG pipeline (see RAG section below)
  metrics.py                — Hand-verified annual figures + derived metrics
  quarterly_metrics.py      — Hand-verified quarterly figures from 10-Q primary documents
  narrative_linker.py       — Detects material changes; triggers RAG for MD&A retrieval
  evaluator.py              — 16-question eval, concurrent execution, Weave A/B reranking
  verify_all.py             — 5-layer verification suite (run before any data change)
  verify_figures.py         — Legacy text-search spot-checker
  download_filings.py       — SEC EDGAR downloader script
eval/
  questions.json            — 16 labeled questions (answerable + unanswerable + soft traps)
  results.json              — Latest eval output (generated at runtime)
  results_history.jsonl     — Append-only run history for trend tracking
vector_store/               — Pre-built LlamaIndex embeddings + filings hash (included in repo)
data/filings/               — Downloaded SEC HTML filings (not in repo, 664MB)
```

## RAG Pipeline

**What is and isn't hardcoded:**
- **Hardcoded:** ticker list (`JNJ/MRK/LLY`) and CIK mapping in `ingest.py`. To add a company, update `TICKER_CIK`, download its filings, delete `vector_store/` to force a rebuild.
- **Dynamic:** index content — `ingest.py` scans `data/filings/` at build time. A filings hash (`vector_store/filings_hash.txt`) detects changes and triggers automatic rebuild.
- **Constants:** `chunk_size=4000`, `overlap=400`, `top_k=8`, model name — tunable but not UI-exposed.

**Query pipeline (per question):**
```
1. Query rewrite     — Haiku rewrites to a clean single-line search query (no markdown)
2. Embed + retrieve  — bge-small-en-v1.5 (local), over-retrieves top_k×4 for narrative Qs
3. Post-filter       — ticker filter + chunk_type filter applied after retrieval
                       (LlamaIndex SimpleVectorStore does not support pre-filter natively)
                       Narrative questions prioritise chunk_type=narrative chunks (MD&A,
                       risk factors, Results of Operations) over financial table chunks
4. Generate answer   — Haiku with citation-mandatory prompt; partial answers preferred
                       over refusals when context is relevant
5. Number verify     — Programmatic cross-check of dollar figures against Layer 1 data.
                       Traced via @weave.op() for every step.
```

**Key ingestion fix — inline XBRL stripping:** SEC 10-K filings use inline XBRL format. Without stripping `ix:` namespace tags, ~20% of chunks contained machine-readable XBRL metadata (`mrk:LagevrioMember us-gaap:Collaborative...`) rather than human-readable narrative. This caused the RAG to systematically return "I cannot find this information" for narrative questions. Fix: `soup.find_all(re.compile(r"^ix:"))` → `tag.unwrap()` in `ingest.py`.

**Retrieval design note:** LlamaIndex's `SimpleVectorStore` (the default) does not support metadata pre-filtering — `filters=` passed to `VectorIndexRetriever` is silently ignored. Post-filtering after retrieval is used instead. Upgrading to ChromaDB or another store would enable proper pre-filtering with no other code changes.

**Optional reranking:** Toggle in the RAG Q&A UI. Uses `cross-encoder/ms-marco-MiniLM-L-2-v2` (~67MB) to rerank top-k candidates, adding ~0.5–1s latency. Run Weave A/B eval to compare with/without before committing.

**LLM:** `claude-haiku-4-5-20251001` — fast, cost-efficient  
**Embeddings:** `BAAI/bge-small-en-v1.5` (HuggingFace, local, free, `embed_batch_size=64`)  
**Index:** LlamaIndex VectorStoreIndex, pre-built and shipped in `vector_store/`

## Dashboard Pages

| Page | What it shows |
|------|--------------|
| Overview | Headline callouts, FY2025 snapshot, annotated revenue chart, comparable per-company metrics |
| Financial Metrics | 6 tabs: Margins, Revenue Growth, Leverage & FCF, R&D, Cost Structure, Quarterly |
| Material Changes | Auto-detected metric movements above materiality thresholds, severity-sorted, → MD&A fetch |
| RAG Q&A | Streaming natural-language Q&A over 1,804 clean chunks from 36 filings; reranking toggle |
| Evaluation | Concurrent local eval (16 Qs, 4 workers, ~1–2 min) + W&B Weave A/B reranking comparison |

## Derived Metrics

All traceable to source filings. `None` where source data unavailable (documented in UI).

| Metric | Formula | Notes |
|--------|---------|-------|
| Revenue YoY growth | (Rev_t / Rev_{t-1} − 1) × 100 | |
| Revenue CAGR | (Rev_2025 / Rev_2021)^(1/4) − 1 | |
| Gross margin | Gross Profit / Revenue × 100 | |
| Operating margin | Operating Income / Revenue × 100 | JNJ 2021/2022: None (see limitations) |
| Net margin | Net Income / Revenue × 100 | |
| COGS % revenue | COGS / Revenue × 100 | |
| SG&A % revenue | SG&A / Revenue × 100 | |
| D/E ratio | Total Debt / Total Equity | |
| Interest coverage | Operating Income / Interest Expense | MRK: None (bundled disclosure) |
| Free cash flow | Operating Cash Flow − Capex | |
| R&D % revenue | R&D Expense / Revenue × 100 | |
| ROE | Net Income / Total Equity × 100 | |
| ROIC | Net Income / (Total Debt + Equity) × 100 | ⚠️ Not standard ROA — total_assets not extracted |

## Data Accuracy: Verification Protocol

All figures in `metrics.py` and `quarterly_metrics.py` pass a 5-layer verification suite (`src/verify_all.py`):

1. **L1 Text search** — each value searched in the HTML of its **own-year** accession (not a later filing's comparative column — this was a deliberate fix after a wrong-column data entry was caught)
2. **L2 Formula check** — Revenue − COGS = Gross Profit; GP-SGA-R&D ≥ 0; YoY SGA ≤40%, R&D ≤60%
3. **L3 Cross-filing consistency** — SGA and R&D (not just revenue) must match across consecutive filings
4. **L4 Quarterly sum** — Q1+Q2+Q3+Q4 = annual 10-K
5. **L5 Reasonableness** — margins and ratios within pharma industry bounds

**Rule:** `python3 src/verify_all.py` must show zero hard failures before any data change.  
**Current status:** L1–L5: zero hard failures.

### Known data limitations

| Item | Status |
|------|--------|
| JNJ FY2021/2022 operating income | `None` — not separately available on continuing-ops basis |
| JNJ revenue FY2021/2022 | Restated to continuing-ops basis (excl. Kenvue). UI warns of discontinuity. |
| MRK interest expense | `None` — bundled in Other (income)/expense, not a separate line item |
| Q1/Q2 2023 quarterly data | Not downloaded. Only Q3 2023 available (downloader limit). |
| Q4 all years | Derived: Annual − (Q1+Q2+Q3). Standard practice; no Q4 10-Q exists. Flagged "DERIVED" in UI. |
| LLY/MRK gross profit & op. income | Derived by subtraction (not on IS face). Calibrated uncertainty: LLY ±0.9pp, MRK ±1.4pp on op. margin. |
| JNJ FY2025 net income | Includes ~$7.2B non-recurring Other income gain. Adjusted net margin ~22.3% vs reported 28.5%. |
| ROIC vs ROA | Using Total Capital (debt+equity) as denominator, not Total Assets |

## Evaluation Framework

**16 questions** across factual, computed, narrative, comparison, and unanswerable categories.

Unanswerable questions include three tiers of difficulty:
- **Obvious out-of-scope** (q7: Pfizer, q8: stock price, q12: 2019 data) — easy refusals
- **Soft hallucination traps** (q13–q15): corpus contains the company but the specific field is genuinely unavailable (JNJ 2021 operating income on continuing-ops basis, MRK interest expense as a line item, LLY Q1 2023 quarterly figures). Tests whether the model fabricates a plausible number.
- **Numerical precision** (q16): tests whether the model retrieves the exact correct figure vs a nearby but wrong one.

**Metrics reported:**
- Answer rate (answerable Qs answered, not refused)
- Citation rate (among answers actually given — denominator excludes refused questions)
- Hallucination rate (unanswerable Qs where model invented an answer)
- Run history tracked in `eval/results_history.jsonl`

**Weave A/B reranking:** `run_weave_evaluation(compare_reranking=True)` runs both `RAGModel(use_reranking=False)` and `RAGModel(use_reranking=True)` and logs llm_score, citation rate, and latency to W&B for side-by-side comparison.
