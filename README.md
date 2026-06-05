# CustomerInsights.AI — Pharma Financial Analysis

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.x-FF4B4B?logo=streamlit&logoColor=white)
![LlamaIndex](https://img.shields.io/badge/LlamaIndex-RAG-blueviolet)
![Claude Haiku](https://img.shields.io/badge/Claude-Haiku-orange?logo=anthropic)
![Answer Rate](https://img.shields.io/badge/Answer%20Rate-90%25-brightgreen)
![Hallucination Rate](https://img.shields.io/badge/Hallucination%20Rate-0%25-brightgreen)
![W&B Weave](https://img.shields.io/badge/Eval-W%26B%20Weave-yellow?logo=weightsandbiases)
![Docker](https://img.shields.io/badge/Docker-containerised-2496ED?logo=docker&logoColor=white)

A three-layer financial intelligence system over SEC filings for **Johnson & Johnson**, **Merck**, and **Eli Lilly** — combining hand-verified structured metrics, RAG-powered Q&A, and automatic narrative linkage.

> *Most financial dashboards show you numbers. This one tells you which numbers to trust, why they moved, and what management said about it — with every claim traced to a specific SEC filing.*

---

## The Problem

Public company filings contain the ground truth on financial performance — but they're 200-page HTML documents. Analysts spend hours finding one number, cross-checking restatements, and connecting a margin collapse to its management explanation. LLMs can help, but hallucinate exact figures at exactly the moments that matter most.

This system separates what the model is **allowed to answer from memory** (nothing) from what it **retrieves and verifies** (everything), with a programmatic number-check that cross-references every dollar figure in the response against hand-verified Layer 1 data.

---

## Architecture

| Layer | What it does | Trust level |
|-------|-------------|-------------|
| **Layer 1 — Structured metrics** (`metrics.py`) | Hand-verified annual + quarterly figures from 10-K/10-Q filings. Every number has an accession number, formula, and 5-layer verification pass. Powers all charts and the material-change detector. | ✅ High — source-traced, programmatically verified |
| **Layer 2 — RAG** (`rag.py`) | LlamaIndex over ~2,100 clean chunks. Query rewrite → ticker/chunk-type post-filter → Layer 1 augmentation → Haiku generation → programmatic number-check. | ⚠️ Medium — answer rate 90%, citation rate 100%, hallucination rate 0% |
| **Layer 3 — Narrative linkage** (`narrative_linker.py`) | Auto-detects metric movements above SEC materiality thresholds (5% revenue, ±3pp margins, ±0.3x D/E), severity-ranks alerts, and pulls MD&A commentary via RAG on demand. | ✅ Grounded in Layer 1 triggers |

---

## Evaluation Results

**16 labeled questions** across factual, computed, narrative, comparison, and unanswerable categories (including soft hallucination traps).

| Metric | Score | Notes |
|--------|-------|-------|
| **Answer rate** | **90%** | 9/10 answerable Qs answered. 1 miss (q10) due to missing prior-year context for comparative question. |
| **Citation rate** | **100%** | Every answer cites `[SOURCE: ticker filing_type period]` |
| **Hallucination rate** | **0%** | All 6 unanswerable Qs correctly refused, including soft traps on genuinely unavailable data |
| **LLM-as-judge score** | **2.5 / 3** | Scored by Claude Haiku: 3=correct+cited, 2=mostly correct, 1=partial |
| **Programmatic grounded** | **93.75%** | Dollar figures cross-checked against Layer 1; near-all answers cite verifiable numbers |

Full traces and A/B reranking comparison logged to **[W&B Weave →](https://wandb.ai/gao-fan-northeastern-university/pharma-rag-eval/weave/evaluations)**

**Key finding from A/B eval:** Reranking (`cross-encoder/ms-marco-MiniLM-L-2-v2`) produces identical llm_score (2.5) with +30s latency — not worth enabling by default.

**Improvement over iterations** (from Weave history):

```
Early version   llm_score 0.7  — pre-fix; 1 hallucination on unanswerable trap
Baseline        llm_score 1.0  — before Layer 1 augmentation
Mid-iteration   llm_score 1.6
Current         llm_score 2.5  — after Layer 1 augmentation + verification fixes
```

Exported evaluation data: [`weave_export_pharma-rag-eval_2026-06-05.jsonl`](./weave_export_pharma-rag-eval_2026-06-05.jsonl)

---

## Key Design Decisions

**Layer 1 augmentation solves RAG's core weakness on financial queries.**
`bge-small-en-v1.5` embedding similarity is weak for structured financial queries — "What was JNJ's FCF in 2022?" doesn't rank the cash flow statement chunk highly. Fix: `_build_layer1_context()` injects verified Layer 1 data directly into the RAG context before vector-retrieved chunks, bypassing embedding retrieval for the numerical component. Fields marked `None` (e.g. JNJ FY2021/2022 operating income) are explicitly labelled "NOT AVAILABLE — do not estimate" to prevent hallucination.

**Programmatic number-check covers raw fields AND derived metrics.**
The original check only looked up raw dollar amounts in `RAW_DATA`. Derived values (FCF, gross margin %, operating margin %, D/E ratio, CAGR) were not in the lookup — correct answers were flagged as mismatches. Fixed: `_build_derived_lookup()` computes all derived metrics at check time and includes them with ±0.1 tolerance for rounding.

**Own-year accession enforcement catches wrong-column data entry.**
LLY FY2024 SGA was entered as $11,094M (the FY2025 value from the comparative column of the FY2025 10-K). The original verification suite missed it because $11,094M *does* appear in that filing — just in the wrong column. Fix: L1 text search now requires each value to appear in its own-year accession, not any filing for that company.

**Inline XBRL stripping is non-negotiable.**
SEC HTML filings embed thousands of `ix:` namespace tags per page. Without stripping, ~20% of chunks contained machine-readable XBRL garbage, causing systematic "I cannot find this information" responses for narrative questions. Fix: `soup.find_all(re.compile(r"^ix:"))` → `tag.unwrap()` before text extraction.

---

## Quick Start

```bash
pip install -r requirements.txt

# Set API keys:
cp .env.example .env
# ANTHROPIC_API_KEY=sk-ant-...
# WANDB_API_KEY=...        (optional, only for Weave eval)
# WANDB_ENTITY=your-org   (optional, for direct Weave links)

streamlit run app.py
```

Opens at `http://localhost:8501`. The `vector_store/` is pre-built and ships with the repo — index loads in ~3s. No rebuild needed unless filings change.

---

## Dashboard Pages

| Page | What it shows |
|------|--------------|
| **Overview** | Headline callouts, FY2025 snapshot, annotated revenue chart with event markers |
| **Financial Metrics** | 6 tabs: Margins, Revenue Growth, Leverage & FCF, R&D, Cost Structure, Quarterly trends |
| **Material Changes** | Auto-detected metric movements above materiality thresholds, severity-sorted, → MD&A fetch |
| **RAG Q&A** | Streaming Q&A over 1,804 chunks from 36 filings; reranking toggle; programmatic number-check |
| **Evaluation** | Local eval (16 Qs, ~3 min) + W&B Weave A/B reranking comparison |

---

## Data Sources

All filings from [SEC EDGAR](https://www.sec.gov/cgi-bin/browse-edgar) via `sec-edgar-downloader`.

| Company | CIK | 10-K | 10-Q |
|---------|-----|------|------|
| Johnson & Johnson | 200406 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |
| Merck | 310158 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |
| Eli Lilly | 59478 | FY2021–FY2025 | Q3 2023, Q1–Q3 2024, Q1–Q3 2025 |

**Q1/Q2 2023 not downloaded** (downloader limit=8; increase to 14 and re-run `src/download_filings.py`).
**Q4 derived** as Annual − (Q1+Q2+Q3) for all years. Flagged "DERIVED" in UI.

---

## Known Limitations

| Item | Status |
|------|--------|
| JNJ FY2021/2022 operating income | `None` — not available on continuing-ops basis after Kenvue restatement |
| JNJ FY2021/2022 revenue | Restated to continuing-ops (excl. Kenvue). UI warns of discontinuity. |
| MRK interest expense | `None` — bundled in Other (income)/expense across all years |
| LLY/MRK FY2025 operating income | Derived by subtraction. Uncertainty: LLY ±0.9pp, MRK ±1.4pp |
| JNJ FY2025 net income | Includes ~$7.2B non-recurring gain. Adjusted net margin ~22.3% vs reported 28.5%. |
| ROIC denominator | Total Capital (debt+equity), not Total Assets — labelled in UI |
| Q10 false refusal | JNJ R&D change question needs 2022 baseline; year extractor only captures 2023 |

---

## Repo Structure

```
app.py                      Streamlit UI (5 pages)
src/
  rag.py                    LlamaIndex RAG + Layer 1 augmentation + number-check
  metrics.py                Hand-verified annual figures (FY2021–FY2025)
  quarterly_metrics.py      Hand-verified quarterly figures
  ingest.py                 HTML parsing, XBRL stripping, chunking
  narrative_linker.py       Material change detection + MD&A retrieval
  evaluator.py              16-question eval + W&B Weave A/B
  verify_all.py             5-layer verification suite
eval/
  questions.json            16 labeled questions
  results.json              Latest eval output
  results_history.jsonl     Append-only run history
weave_export_pharma-rag-eval_2026-06-05.jsonl   Weave evaluation export (12 runs)
vector_store/               Pre-built embeddings (ships with repo, loads in ~3s)
data/filings/               SEC HTML filings (not in repo, 664MB)
```
