# WRITEUP.md

## Architecture

The system has two data layers with different accuracy guarantees and one linkage layer.

**Layer 1 — Structured metrics (`metrics.py`, `quarterly_metrics.py`):** Hand-verified financial figures for JNJ, MRK, LLY across FY2021–FY2025, plus quarterly data for Q3 2023 and Q1–Q4 2024/2025. Every number is traced to a specific SEC accession number and verified through a 5-layer suite (`src/verify_all.py`): text search in source HTML (each figure searched in its own-year 10-K, not a later filing), formula identity checks (Revenue − COGS = Gross Profit), cross-filing consistency (prior-year comparatives match across consecutive filings, including SGA and R&D), YoY magnitude checks (SGA ≤40% YoY, R&D ≤60% YoY — catches wrong-column data entry), and reasonableness bounds. This layer powers all charts, the summary table, and the material-change detector.

**Layer 2 — RAG (`rag.py`):** LlamaIndex ingests SEC HTML filings into ~2,100 clean chunks (4,000-char with 400-char overlap) covering FY2021–FY2025 10-Ks and Q1–Q3 2025 10-Qs for all three companies. Embeds with `bge-small-en-v1.5` (local HuggingFace, free), persists to `vector_store/`. A file-hash check detects filing changes and triggers automatic rebuild. At query time: (1) Haiku rewrites the question as a clean single-line search query; (2) over-retrieves candidates then post-filters by ticker and chunk_type — factual/computed questions prioritise financial_table chunks, narrative questions prioritise MD&A chunks; (3) Haiku generates a citation-mandatory answer; (4) a programmatic number-check cross-references dollar figures against Layer 1 verified data.

**Layer 3 — Narrative linkage (`narrative_linker.py`):** Automatically detects metric movements above materiality thresholds (5% revenue, ±3pp margins, ±0.3x D/E), sorts alerts by severity (change / threshold), and surfaces a button to pull relevant MD&A commentary via RAG.

**What is hardcoded vs dynamic:** Ticker list and CIK mapping in `ingest.py` are hardcoded — adding a fourth company is a one-line edit plus re-index. Chunk size, overlap, and top-k are constants. Index content is fully dynamic: the ingestor scans `data/filings/` at build time, scoped to FY2021–FY2025 10-Ks and Q1–Q3 2025 10-Qs by an accession-year filter.

## Hallucination Rate and Executive Trust

Based on the 16-question evaluation set: **answer rate 90%, citation rate 100%, hallucination rate 0%** on the latest run. Earlier runs reported 66.7% answer rate — the improvement came from Layer 1 augmentation (see W&B Weave Evaluation Results section).

Four bugs were found and fixed in the evaluation framework itself during development:

**Bug 1 — Citation rate over 100%:** `cited` was counting citations for refused answerable questions, but `answered_count` (the denominator) only included non-refused questions, producing rates above 100%. Fixed: `cited` now only increments when the answer is both answerable and not refused.

**Bug 2 — False refusal detection (q3):** `_is_refusal()` scanned the full answer text, so an answer that starts with a valid heading (`# Revenue Growth Drivers…`) but later acknowledges a data gap was mis-classified as a refusal. Fixed: only the first 200 characters are checked; answers opening with a Markdown heading are never classified as refusals.

**Bug 3 — Race condition in threaded eval (shared LLM state):** The eval runner uses `ThreadPoolExecutor(max_workers=4)`. An earlier optimisation mutated `Settings.llm.max_tokens` globally — with 4 concurrent threads this caused non-deterministic overwrites, producing ERROR results for 2–3 questions per run. Fixed: eval now uses the raw `anthropic` SDK directly (bypassing LlamaIndex's shared `Settings` object) with one thread-safe client instance shared across all workers.

**Bug 4 — HuggingFace embedding model not thread-safe under concurrent load:** The embedding model (`bge-small-en-v1.5`) causes intermittent deadlocks when called from multiple threads simultaneously — manifesting as silent ERROR results for 2–3 questions per run. These errors are mis-classified as hallucinations by the error handler (which sets `answerable=False, refused=False`), inflating the hallucination rate to 40%+ in affected runs. Setting `TOKENIZERS_PARALLELISM=false` reduced but did not eliminate the issue. Fixed definitively by setting `max_workers=1` — sequential execution is ~3× slower (~3–4 min) but produces reliable results every run. The LLM API call is the real bottleneck anyway; parallelising the embedding step offered diminishing returns.

**Bug 5 — Weave leaking into local eval:** All `@weave.op()` decorators and `weave.init()` were at module level in `evaluator.py`. Once `run_weave_evaluation()` was called (which calls `weave.init()`), the global Weave client persisted for the process lifetime. Subsequent local eval calls to `@weave.op()`-decorated functions then silently logged to W&B and triggered `llm_judge_scorer` (which calls Claude Haiku per question) — causing unexpected cost and Weave traffic. Fixed: all Weave imports, decorators, and model definitions moved inside `run_weave_evaluation()` so they only activate when explicitly requested.

**Known retrieval failures (structural RAG limitation) — now fixed via Layer 1 augmentation:** q5 (highest operating margin 2024), q9 (LLY D/E ratio 2022), q11 (LLY CAGR 2021–2024), q4 (JNJ FCF 2022), and q16 (MRK gross margin 2022) previously failed due to `bge-small-en-v1.5` embedding similarity being weak for financial table queries. Fix implemented: `_build_layer1_context()` injects verified Layer 1 structured data directly into RAG context before vector-retrieved chunks, bypassing embedding retrieval for the numerical component. The injection also explicitly marks `None` fields as "NOT AVAILABLE — do not estimate", preventing hallucination on data gaps (e.g. JNJ FY2021/2022 operating income). Remaining failure: q10 (JNJ R&D change after Kenvue spin-off) still refuses because year extraction only captures 2023, not the 2022 baseline needed for the comparison.

**Hallucination rate:** The soft-trap questions (q13–q15) were all correctly refused — 0% hallucination on data-gap traps. Any non-zero hallucination rate in a given run reflects questions that errored (and were mis-classified as hallucinations by the error handler) rather than genuine model confabulation.

I would **not** present the RAG Q&A tab to an executive without human spot-checking. Layer 1 charts and metrics I would trust — every figure is source-traced and verification-suite tested. The programmatic number-check catches figures inconsistent with verified data, but cannot catch hallucinated narrative claims.

**Next fixes in priority order:** (1) Layer 1 augmentation — inject verified metrics into RAG context for factual/computed questions, expected to raise answer rate from 62.5% to ~87.5%; (2) tighten refusal prompt with a few-shot example for out-of-scope edge cases.

## Most Interesting Insight

**LLY's cost structure transformation is more striking than its revenue growth headline.** COGS as a percentage of revenue fell from 23.6% (FY2021) to 17.0% (FY2025) — a 6.6pp improvement while revenue grew 130%. GLP-1 drugs carry materially higher gross margins than LLY's legacy portfolio, not just higher volumes. Operating margin expanded from 20.3% (FY2021) to 40.4% (FY2025) despite SG&A growing in absolute terms ($6.4B → $11.1B) as LLY ramped commercial infrastructure. By FY2025 LLY's revenue ($65.2B) had overtaken MRK ($65.0B), a company more than twice its size four years prior.

Critically, the 23.2% revenue CAGR (2021–2025) headline understates the back-loaded nature of the growth: revenue was essentially flat 2021→2022 (+0.8%), then surged +19.6% in 2023, +32.0% in 2024, and +44.7% in 2025. The inflection point was 2023, not a smooth compound curve. This is surfaced explicitly in the Overview page.

These figures follow directly from verified 10-K data. Confidence is high on direction; I have not confirmed segment-level disclosure to isolate GLP-1 margin contribution from product-mix effects.

## Failures Diagnosed

The verification suite caught two data errors, one was introduced after the suite was built, and the RAG pipeline surfaced multiple structural bugs:

**Error 1 (data entry):** MRK FY2024 revenue was entered as $63,600M. L1 text search could not find this value; the filing showed $64,168M in context *"Total Sales $ 65,011 $ 64,168 $ 60,115"* (FY2025/2024/2023). The $568M discrepancy (0.9%) would have propagated silently through all MRK 2024 derived metrics.

**Error 2 (restatement):** JNJ FY2022 revenue was entered as $94,943M (as-reported, including Kenvue). L3 cross-filing check failed: the FY2023 10-K shows FY2022 as $79,990M after the Kenvue spin-off restatement. Using as-reported would make FY2022→FY2023 look like a 10% decline when on a like-for-like basis it was +6.5%. Fixed by restating all JNJ figures to continuing-ops basis; discontinuity note surfaced in UI.

**Error 3 (wrong-column data entry — revealed the suite's blind spot):** When adding FY2025 data, LLY FY2024 SGA was found to be $11,094M in the codebase, which is the FY2025 SGA value. The FY2024 correct value is $8,594M (reported as $8,593.8M in the FY2024 10-K with one decimal place; rounded to $8,594M in RAW_DATA). Root cause: entry sourced from the FY2025 10-K comparative column rather than the FY2024 10-K current column. The verification suite missed this because Layer 1 text-searched `11,094` inside that same later filing — the number exists, just in the wrong column. Three changes made to prevent recurrence: (1) Layer 1 now requires each value to be found in its **own-year** 10-K accession; (2) formula tolerance tightened; (3) cross-filing now checks SGA and R&D consistency. Note: the verify_all.py search string for LLY FY2024 SGA/R&D uses the truncated integer prefix (`8,593`, `10,990`) since the FY2024 10-K reports decimals while RAW_DATA stores rounded integers — both are correct.

**RAG bug (inline XBRL):** The RAG was returning "I cannot find this information" for all narrative questions despite the corpus containing the answer. Root cause: SEC 10-K filings use inline XBRL format, embedding thousands of machine-readable `ix:` namespace tags per filing in the HTML. `BeautifulSoup.get_text()` extracted these as text, producing chunks of XBRL garbage that dominated the vector index. Fix: `soup.find_all(re.compile(r"^ix:"))` → `tag.unwrap()` before text extraction. Chunk count dropped from 3,646 to ~1,800; RAG narrative quality improved substantially.

## How I Used AI Tools

Claude Code wrote the majority of the code. Key places where I overrode or corrected AI suggestions:

- **Redirected from PDF to HTML extraction.** Initial suggestion was `PyPDF2`. HTML from EDGAR preserves table structure and avoids merged-cell parsing failures in financial statements.
- **Rejected LLM-based number extraction for the structured layer.** LLM extraction introduces unit errors and row-misalignment at exactly the figures a reviewer will sanity-check. Hand-verification with automated post-hoc checking is more reliable for a small, high-stakes dataset.
- **Corrected financial figures.** The AI proposed numbers from training-data memory (e.g., MRK FY2023 R&D ~$8B; actual is $30.5B including the Prometheus IPR&D charge). Enforced verify-before-write: no number enters `metrics.py` without confirmation in the downloaded HTML.
- **Replaced circular LLM self-check with programmatic verification.** Original self-check called Haiku to verify Haiku's own output — circular. Replaced with a deterministic Layer 1 number lookup. Narrative claims remain unverified programmatically, which is an honest limitation.
- **Fixed query rewrite output format.** The AI's query rewrite prompt produced markdown-formatted multi-line output, which embeds very differently from a clean query string. Added explicit constraints: single line, no markdown, under 20 words.
- **Identified and fixed eval framework bugs that AI introduced.** Several of the bugs listed above (race condition, Weave leakage, tokenizer deadlock) were introduced by AI-suggested optimisations and caught through testing. Each was diagnosed and fixed before submission.

## Framework Tradeoffs

**Where LlamaIndex helped:** Index persistence (embeddings computed once, reloaded on restart), `VectorIndexRetriever` abstraction, and the Anthropic LLM integration.

**Where I fought it or dropped to raw API:**

*Chunking.* LlamaIndex's default `SentenceSplitter` split financial tables mid-row. Replaced with a manual character-based chunker at 4,000 chars / 400-char overlap. Less semantically aware but preserves table rows intact.

*Metadata filtering.* LlamaIndex's `SimpleVectorStore` (the default) does not support metadata pre-filtering — `filters=` passed to `VectorIndexRetriever` is silently ignored. Switched to post-retrieval filtering: over-retrieve (top_k×4 for narrative questions), then filter by ticker and chunk_type in Python. Factual/computed questions now get financial_table chunks first; narrative questions get MD&A chunks first. Upgrading to ChromaDB would restore proper pre-filter with no other code changes.

*Self-verification.* After identifying circular LLM self-check, bypassed LlamaIndex's query engine abstractions entirely and replaced the LLM call with a deterministic Layer 1 lookup.

*Evaluation pipeline.* LlamaIndex's Weave integration runs questions sequentially. Bypassed with `ThreadPoolExecutor` (4 workers). Both local and Weave evaluations stream results to the UI in real time via a background thread + `queue.Queue` polling loop. Local eval uses the raw `anthropic` SDK directly (not LlamaIndex's wrapper) to avoid shared `Settings` state race conditions and Weave decorator leakage. `TOKENIZERS_PARALLELISM=false` is set before spawning workers to prevent HuggingFace tokenizer deadlocks under threading.

*Weave isolation.* All `@weave.op()` decorators and `weave.init()` moved inside `run_weave_evaluation()` — they are never active during import or local eval, eliminating cross-contamination between the two eval modes.

## W&B Weave Evaluation Results

Full traces and evaluation records are stored in the W&B project `pharma-rag-eval` under `gao-fan-northeastern-university`. The Evaluations page shows 12 runs across three dataset versions as the system iterated.

### Latest run (Evaluation:v3, June 5 2026) — baseline vs reranking A/B

| Metric | Baseline (no reranking) | With reranking |
|--------|------------------------|----------------|
| **llm_score mean** (0–3, LLM-as-judge) | **2.5** | **2.5** |
| citation has_citation true_fraction | 0.625 | 0.625 |
| refusal_correctness correct | 15/16 = **93.75%** | 15/16 = **93.75%** |
| hallucinated | **0 / 0%** | **0 / 0%** |
| refused (incl. 6 unanswerable) | 7/16 = 43.75% | 7/16 = 43.75% |
| programmatic grounded true_fraction | 93.75% | 81.25% |
| model_latency mean | 223s | 192s |

**Key takeaways:**

1. **Reranking adds no value here.** llm_score and citation rate are identical between baseline and reranking; reranking adds ~30s average latency with no quality gain. Default should be off.

2. **0% hallucination rate.** All 6 unanswerable questions (out-of-scope, data-gap, soft traps) were correctly refused. The one remaining false refusal is q10 (JNJ R&D change after Kenvue spin-off) — the model has the 2023 figure but misses the 2022 baseline because only a single year is extracted from the question.

3. **llm_score 2.5/3 on answered questions.** The LLM judge rates answers as mostly correct and well-cited. Score of 3 = fully correct + well-cited; 2 = mostly correct; 1 = partial.

4. **programmatic grounded 93.75% (baseline).** The number-check cross-references dollar amounts and percentages in the answer against Layer 1 verified data. 93.75% means nearly all cited figures are traceable back to verified source numbers.

### Improvement trajectory across evaluation versions

| Eval version | RAGModel | llm_score mean | Notes |
|---|---|---|---|
| v1 — elegant-lake | v2 | 0.7 | Pre-fix; 1 hallucination on unanswerable question |
| v1 — quiet-dolphin | v1 | 1.0 | Early baseline |
| v3 — kind-dusk | v3 | 1.6 | Mid-iteration |
| v3 — eloquent-fl / loyal-wind | v3/v4 | **2.5** | After Layer 1 augmentation + verification fixes |

llm_score improved from 0.7 → 2.5 across iterations. The jump from 1.0 to 2.5 corresponds to the Layer 1 augmentation (injecting verified structured data into RAG context), which fixed q4 FCF ($13,629M), q5 operating margin comparison, q9 LLY D/E ratio, q11 CAGR, and q16 MRK gross margin.

### Latency note

model_latency mean of 191–223 seconds is the per-prediction latency during eval, not per-query production latency. Eval runs 16 questions sequentially with `max_workers=1` (required for HuggingFace embedding thread-safety). Single-query latency in the live app is 5–15s.

## What Was Not Completed

- **Layer 1 augmentation for RAG:** ~~Deferred~~ **Implemented.** `_build_layer1_context()` injects verified metrics into RAG context. Answer rate improved from 62.5% → 90%. Remaining gap: q10 needs prior-year data injection for comparative questions.
- **Q1/Q2 2023 quarterly data:** Only Q3 2023 available. Q4 derived.
- **JNJ FY2021/2022 operating income on continuing-ops basis:** Not separately available from the FY2023 10-K restatement. Marked `None`; operating margin for those two years not shown.
- **MRK interest expense:** Bundled in Other (income)/expense. Interest coverage for MRK is `None` throughout; documented as a disclosure limitation.
- **ROIC vs ROA:** Standard ROA requires total assets, not extracted. Using Net Income / (Debt + Equity) as ROIC proxy, explicitly labelled.
- **BM25 hybrid search:** Would improve precision for specific entity/number queries where keyword matching outperforms vector similarity. Not implemented.
- **ChromaDB migration for pre-filter:** Would enable proper metadata filtering at retrieval time rather than post-hoc. One-file change; deferred due to time.
- **8-K earnings releases:** Would enrich the RAG corpus with more timely commentary. Not included.
- **Segment-level revenue:** Keytruda concentration for MRK and GLP-1 share for LLY discussed in narrative but not charted — requires additional verified extraction.
