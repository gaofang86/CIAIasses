# WRITEUP

## Architecture

Three layers with different accuracy guarantees:

**Layer 1 — Structured metrics** (`metrics.py`, `quarterly_metrics.py`): Hand-verified annual and quarterly figures for JNJ, MRK, LLY across FY2021–FY2025. Every number is traced to a specific SEC accession number and passes a 5-layer verification suite: own-year text search (each value found in its own 10-K, not a later comparative column), formula identity checks, cross-filing consistency on SGA/R&D, quarterly sum reconciliation, and reasonableness bounds. Powers all charts, the summary table, and the material-change detector.

**Layer 2 — RAG** (`rag.py`): LlamaIndex over ~2,100 clean chunks (4,000-char, 400-char overlap) from 36 filings. At query time: (1) Haiku rewrites the question as a clean search query; (2) over-retrieves then post-filters by ticker and chunk_type — factual questions prioritise financial_table chunks, narrative questions prioritise MD&A chunks; (3) Layer 1 augmentation injects verified structured data directly into context, bypassing embedding retrieval for numerical queries; (4) Haiku generates a citation-mandatory answer; (5) programmatic number-check cross-references dollar amounts and percentages against Layer 1 data. `bge-small-en-v1.5` embeddings are local and free.

**Layer 3 — Narrative linkage** (`narrative_linker.py`): Auto-detects metric movements above materiality thresholds (5% revenue, ±3pp margins, ±0.3x D/E), severity-ranks alerts, and retrieves MD&A commentary on demand.

---

## Hallucination Rate and Executive Trust

Latest run: **answer rate 90%, citation rate 100%, hallucination rate 0%**. Evaluated on 16 labeled questions including soft hallucination traps (questions where the company is in-corpus but the specific figure is genuinely unavailable). All 6 unanswerable questions correctly refused. One answerable question (q10 — JNJ R&D change after Kenvue) still false-refused because year extraction captures only 2023, missing the 2022 baseline needed for comparison.

I would **not** present the RAG Q&A tab to an executive without spot-checking. Layer 1 charts and tables I would trust — every figure is source-traced and verification-suite tested. The programmatic number-check catches figures inconsistent with Layer 1, but cannot catch hallucinated narrative claims. Fix first: inject prior-year context for comparative questions (fixes q10); then replace `bge-small-en-v1.5` with a finance-tuned embedding model to reduce retrieval failures on structured queries.

Five bugs were found and fixed in the evaluation framework itself: citation rate denominator error (cited/answered, not cited/total); refusal detector firing on Markdown headings; LLM shared-state race condition under threading; HuggingFace tokenizer deadlock (fixed by `max_workers=1`); Weave decorator leaking into local eval. Each is documented because they produced misleading metrics (40%+ apparent hallucination rate) before being diagnosed.

---

## Most Interesting Insight

**LLY's cost structure transformation is more striking than its revenue growth headline.** COGS as a percentage of revenue fell from 23.6% (FY2021) to 17.0% (FY2025) — a 6.6pp improvement while revenue grew 130%. GLP-1 drugs carry materially higher gross margins than LLY's legacy portfolio, not just higher volumes. Operating margin expanded from 20.3% to 40.4% despite SG&A growing in absolute terms ($6.4B → $11.1B). By FY2025, LLY's revenue ($65.2B) had overtaken MRK ($65.0B), a company more than twice its size four years prior. Revenue growth was back-loaded: flat 2021→2022 (+0.8%), then +19.6%, +32.0%, +44.7% in successive years. The inflection point was 2023, not a smooth compound curve.

Confidence is high on direction. Segment-level data to isolate GLP-1 margin contribution from product-mix effects was not extracted.

---

## Failures Diagnosed

**Error 1 — Data entry:** MRK FY2024 revenue entered as $63,600M. L1 text search failed; filing shows $64,168M. The $568M (0.9%) discrepancy would have propagated through all MRK 2024 derived metrics.

**Error 2 — Restatement not applied:** JNJ FY2022 revenue entered as $94,943M (as-reported, incl. Kenvue). L3 cross-filing check failed; FY2023 10-K shows $79,990M continuing-ops. Using as-reported makes FY2022→FY2023 look like −10% when like-for-like was +6.5%. Fixed: all JNJ figures restated to continuing-ops; discontinuity surfaced in UI.

**Error 3 — Wrong column, invisible to naive text search:** LLY FY2024 SGA entered as $11,094M (the FY2025 value from the FY2025 10-K comparative column). The number exists in that filing — just in the wrong year's column. The verification suite initially missed it because L1 text-searched inside that same later filing. Fix: L1 now requires each value to appear in its own-year accession; cross-filing consistency added for SGA and R&D.

**RAG bug — Inline XBRL:** The RAG returned "I cannot find this information" for all narrative questions. Root cause: SEC HTML embeds thousands of `ix:` XBRL tags per filing. `BeautifulSoup.get_text()` extracted them as text garbage, dominating the vector index. Fix: `soup.find_all(re.compile(r"^ix:"))` → `tag.unwrap()` before extraction. Chunk count fell from 3,646 to ~1,800.

---

## How the System Handles Conflicting Figures

The system does not silently pick one figure when filings disagree — it surfaces the conflict.

**JNJ FY2022 revenue — two valid numbers:** As-reported $94,943M (pre-spin-off FY2022 10-K, includes Kenvue) vs. $79,990M continuing-ops (FY2023 10-K restated). The Layer 1 context block injects an explicit restatement warning; the model cites $79,990M and explains why. The revenue chart flags the discontinuity with an annotation showing both values.

**JNJ FY2022 FCF:** Later filings show CFO $21,194M (as-reported). Layer 1 uses $17,394M (continuing-ops). The restatement note prevents the model from substituting the larger figure when RAG retrieves a later comparative chunk.

**MRK FY2023 operating income collapse:** Fell from $14.5B to $5.7B. The system does not treat this as operating deterioration — it auto-detects the swing, severity-ranks it, and RAG correctly attributes it to the $10.2B Prometheus Biosciences IPR&D charge (non-cash, non-recurring), not margin compression.

---

## How I Used AI Tools

Claude Code wrote the majority of the code. Key overrides:

- **Redirected from PDF to HTML extraction** — PDF parsers fail on merged table cells in financial statements. SEC EDGAR HTML preserves table structure.
- **Rejected LLM-based number extraction** — LLMs introduce unit errors and row-misalignment on exactly the figures a reviewer will sanity-check. Hand-verification with programmatic post-hoc checking is more reliable for a small, high-stakes dataset.
- **Corrected financial figures from AI training memory** — AI proposed MRK FY2023 R&D ~$8B; actual is $30.5B including the Prometheus IPR&D charge. Enforced verify-before-write.
- **Replaced circular LLM self-check** — Original self-check called Haiku to verify Haiku's own output. Replaced with deterministic Layer 1 number lookup.
- **Diagnosed eval bugs AI introduced** — Race condition, Weave leakage, and tokenizer deadlock were all introduced by AI-suggested optimisations and caught through testing.

---

## Framework Tradeoffs

**LlamaIndex helped with:** Index persistence (embeddings computed once, reloaded on restart), VectorIndexRetriever abstraction, Anthropic LLM integration.

**Where I fought it or dropped to raw API:**
- *Chunking*: Default `SentenceSplitter` split financial tables mid-row. Replaced with manual 4,000-char chunker.
- *Metadata filtering*: `SimpleVectorStore` silently ignores `filters=` on `VectorIndexRetriever`. Post-retrieval filtering used instead (over-retrieve × 4, filter in Python). ChromaDB would restore proper pre-filtering.
- *Eval pipeline*: Raw `anthropic` SDK used directly to avoid LlamaIndex shared `Settings` race conditions and Weave decorator leakage.

---

## W&B Weave Evaluation

Full traces at [pharma-rag-eval](https://wandb.ai/gao-fan-northeastern-university/pharma-rag-eval/weave/evaluations). Export: `weave_export_pharma-rag-eval_2026-06-05.jsonl`.

| | Baseline | With reranking |
|--|--|--|
| llm_score (0–3) | **2.5** | **2.5** |
| citation true_fraction | 0.625 | 0.625 |
| refusal correct | 15/16 = 93.75% | 15/16 = 93.75% |
| hallucinated | 0 | 0 |
| model_latency mean | 223s | 192s |

**Reranking verdict:** Identical score, higher latency — not worth enabling. Default changed to off.

**Score progression across versions:** 0.7 → 1.0 → 1.6 → **2.5** (current). The jump to 2.5 corresponds to Layer 1 augmentation, which fixed q4 FCF, q5 margin comparison, q9 D/E ratio, q11 CAGR, and q16 gross margin in a single change.

---

## What Was Not Completed

- **Q1/Q2 2023 quarterly data** — Only Q3 2023 downloaded. Re-run `src/download_filings.py` with `limit=14`.
- **Segment-level revenue** — Keytruda (MRK) and GLP-1 (LLY) contribution not charted; requires additional verified extraction.
- **BM25 hybrid search** — Would improve precision for entity/number queries where vector similarity underperforms.
- **ChromaDB migration** — Enables proper metadata pre-filtering; currently post-filtering after over-retrieval.
- **Prior-year context injection** — Would fix q10 (comparative questions needing year−1 baseline).
- **MRK interest expense / JNJ FY2021–22 operating income** — Disclosure limitations; documented as `None` in data and UI.
