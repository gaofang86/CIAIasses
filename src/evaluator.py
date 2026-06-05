"""
Evaluation framework with W&B Weave integration.

Two modes:
  run_evaluation()       — lightweight local eval (no Weave needed), saves results.json
  run_weave_evaluation() — full Weave Evaluation with LLM-as-judge scorer, logs to W&B
"""
import json
import re
import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime

QUESTIONS_FILE = Path(__file__).parent.parent / "eval" / "questions.json"
RESULTS_FILE = Path(__file__).parent.parent / "eval" / "results.json"

REFUSAL_PHRASES = [
    "cannot find",
    "not in the provided",
    "i don't have",
    "not available",
    "outside the scope",
    "no information",
    "unable to find",
    "not contained",
    "not present",
]


def _is_refusal(answer: str) -> bool:
    # Only check the opening ~200 chars: an answer that starts with a heading
    # or substantive content is not a refusal even if it later acknowledges gaps.
    stripped = answer.strip()
    if stripped.startswith("#"):
        return False
    check = stripped[:200].lower()
    return any(phrase in check for phrase in REFUSAL_PHRASES)


def _has_citation(answer: str) -> bool:
    return bool(re.search(r'\[SOURCE:', answer, re.IGNORECASE))


# ── Weave scorers & model — defined lazily inside run_weave_evaluation() ──────
# NOT at module level: importing weave and applying @weave.op() at module level
# registers these functions with Weave's global client. If weave.init() was
# previously called (e.g. from a Weave eval run), subsequent local eval calls
# to @weave.op()-decorated functions would log to W&B and trigger llm_judge_scorer
# (which calls Claude Haiku), causing unexpected cost and Weave traffic.
# Solution: define and decorate everything inside run_weave_evaluation() so
# Weave is only active for that function's scope.

# ── Weave model wrapper — also defined lazily (see run_weave_evaluation) ──────
# RAGModel and scorers are constructed inside run_weave_evaluation() below.


# ── Public API ────────────────────────────────────────────────────────────────

def _eval_one(q: dict, query_fn, on_done=None) -> dict:
    """Evaluate a single question. Calls on_done(result) when complete."""
    resp = query_fn(q["question"])
    answer = resp.get("answer", "")
    sources = resp.get("sources", [])
    refused = _is_refusal(answer)
    has_cite = _has_citation(answer) or len(sources) > 0
    result = {
        "id": q["id"],
        "question": q["question"],
        "expected": q["expected_answer"],
        "actual": answer[:500],
        "answerable": q["answerable"],
        "category": q["category"],
        "refused": refused,
        "has_citation": has_cite,
        "sources": [s.get("source", "") for s in sources[:3]],
    }
    if on_done:
        on_done(result)
    return result


def run_evaluation(query_fn, max_workers: int = 1, progress_callback=None) -> dict:
    """
    Local eval with sequential question execution (max_workers=1 by default).
    HuggingFace embedding model is not thread-safe under concurrent load —
    parallel workers cause intermittent deadlocks that produce silent ERROR
    results and inflate the hallucination rate. Sequential execution is slower
    (~3–4 min) but produces reliable results every run.
    Uses skip_rewrite=True and max_tokens=768 to reduce latency per question.

    progress_callback(completed: int, total: int, latest: dict) — called after each
    question finishes, safe to call from a background thread.
    Saves results.json + appends to results_history.jsonl.
    """
    from src.rag import _prepare_query, _programmatic_number_check, UNANSWERABLE_PROMPT
    import anthropic as _anthropic_sdk

    # HuggingFace tokenizers deadlock when forked across threads with parallelism enabled.
    # Disable it before spawning workers so embedding calls are thread-safe.
    os.environ["TOKENIZERS_PARALLELISM"] = "false"

    # Use the raw Anthropic SDK directly — avoids LlamaIndex Settings shared state
    # and @weave.op() decorated wrappers (which log to W&B if weave was previously
    # initialised by run_weave_evaluation in the same process).
    _api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    # One SDK client shared across threads — anthropic.Anthropic is thread-safe.
    _client = _anthropic_sdk.Anthropic(api_key=_api_key)

    def query_fn(question):
        rewritten, sources, context, nodes = _prepare_query(question, skip_rewrite=True)
        if not nodes:
            return {"answer": "I cannot find this information in the provided filings.",
                    "sources": [], "rewritten_query": question, "verification": {}}
        prompt = UNANSWERABLE_PROMPT.format(context=context, question=question)
        # Retry up to 3 times on rate limit (429) with exponential backoff
        last_exc = None
        for attempt in range(3):
            try:
                resp = _client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=768,
                    messages=[{"role": "user", "content": prompt}],
                )
                answer = resp.content[0].text.strip()
                # Call programmatic check directly — bypass @weave.op() on _verify_answer
                prog = _programmatic_number_check(answer)
                verification = {"grounded": not prog["mismatches"],
                                "issues": "; ".join(prog["mismatches"]),
                                "programmatic_check": prog}
                return {"answer": answer, "sources": sources,
                        "rewritten_query": question, "verification": verification}
            except _anthropic_sdk.RateLimitError as e:
                last_exc = e
                wait = 60 * (attempt + 1)  # 60s, 120s, 180s
                print(f"  [Rate limit] question '{question[:50]}…' — waiting {wait}s (attempt {attempt+1}/3)")
                time.sleep(wait)
            except Exception as e:
                raise
        # All retries exhausted — re-raise last rate limit error
        raise last_exc

    questions = json.loads(QUESTIONS_FILE.read_text())
    questions_by_id = {q["id"]: q for q in questions}
    total = len(questions)
    results_map: dict[str, dict] = {}
    completed_count = [0]  # mutable for closure

    def _on_done(result):
        completed_count[0] += 1
        if progress_callback:
            progress_callback(completed_count[0], total, result)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_eval_one, q, query_fn, _on_done): q["id"] for q in questions}
        for future in as_completed(futures):
            qid = futures[future]
            try:
                results_map[qid] = future.result()
            except Exception as e:
                err_str = str(e)
                is_rate_limit = (
                    "429" in err_str
                    or "rate_limit" in err_str.lower()
                    or "rate limit" in err_str.lower()
                    or isinstance(e, _anthropic_sdk.RateLimitError)
                )
                orig_q = questions_by_id.get(qid, {})
                # Rate-limited results: mark as refused (not answered), so they
                # are never counted as hallucinations. Answerable Qs will be
                # counted as "not answered" (lowering answer rate, which is honest).
                results_map[qid] = {
                    "id": qid,
                    "question": orig_q.get("question", ""),
                    "expected": orig_q.get("expected_answer", ""),
                    "error": err_str,
                    "answerable": orig_q.get("answerable", False),
                    "category": orig_q.get("category", "unknown"),
                    "refused": True,   # treat as refusal — not a hallucination
                    "has_citation": False,
                    "actual": "RATE_LIMITED" if is_rate_limit else "ERROR",
                    "rate_limited": is_rate_limit,
                    "sources": [],
                }

    # Preserve original question order
    id_order = [q["id"] for q in questions]
    results = [results_map[qid] for qid in id_order if qid in results_map]

    correct = cited = hallucinated = total_answerable = total_unanswerable = rate_limited_count = 0
    for r in results:
        if r.get("rate_limited"):
            rate_limited_count += 1
        if r.get("answerable"):
            total_answerable += 1
            if not r.get("refused"):
                correct += 1
                if r.get("has_citation"):
                    cited += 1
        else:
            total_unanswerable += 1
            # Only count as hallucination if answered (not refused) AND not a technical error
            if not r.get("refused") and not r.get("rate_limited") and r.get("actual") not in ("ERROR", "RATE_LIMITED"):
                hallucinated += 1

    answered_count = sum(1 for r in results if r.get("answerable") and not r.get("refused"))
    summary = {
        "run_at": datetime.utcnow().isoformat() + "Z",
        "total_questions": len(questions),
        "answerable_questions": total_answerable,
        "unanswerable_questions": total_unanswerable,
        "answer_rate": round(correct / total_answerable * 100, 1) if total_answerable else 0,
        # Citation rate = cited answers / answers actually given (not refused) on answerable Qs
        "citation_rate_on_answered": round(cited / answered_count * 100, 1) if answered_count else 0,
        "hallucination_rate": round(hallucinated / total_unanswerable * 100, 1) if total_unanswerable else 0,
        "hallucinated_count": hallucinated,
        "rate_limited_count": rate_limited_count,
        "results": results,
    }
    RESULTS_FILE.write_text(json.dumps(summary, indent=2))

    # Append to history log (one JSON object per line)
    history_file = RESULTS_FILE.parent / "results_history.jsonl"
    with history_file.open("a") as f:
        f.write(json.dumps({k: v for k, v in summary.items() if k != "results"}) + "\n")
    print(f"\nDone. Results saved to {RESULTS_FILE}")
    return summary


def run_weave_evaluation(wandb_project: str = "pharma-rag-eval",
                         compare_reranking: bool = True,
                         progress_queue=None) -> None:
    """
    Full Weave Evaluation with LLM-as-judge. Logs traces + scores to W&B.
    All Weave imports and @weave.op() decorators are applied here, inside this
    function, so they only activate when Weave eval is explicitly requested —
    not on every app import.
    """
    import weave
    from weave import Evaluation

    weave.init(wandb_project)

    # ── Define scorers locally so @weave.op() only activates here ──────────────
    @weave.op()
    def refusal_correctness(answerable: bool, model_output: dict) -> dict:
        answer = model_output.get("answer", "")
        refused = _is_refusal(answer)
        if answerable:
            return {"correct": not refused, "hallucinated": False, "refused": refused}
        return {"correct": refused, "hallucinated": not refused, "refused": refused}

    @weave.op()
    def citation_scorer(answerable: bool, model_output: dict) -> dict:
        answer = model_output.get("answer", "")
        sources = model_output.get("sources", [])
        has_cite = _has_citation(answer) or len(sources) > 0
        return {"has_citation": has_cite and answerable}

    @weave.op()
    def llm_judge_scorer(question: str, expected_answer: str, answerable: bool,
                         model_output: dict) -> dict:
        if not answerable:
            return {"llm_score": None, "llm_reasoning": "skipped (unanswerable question)"}
        answer = model_output.get("answer", "")
        if _is_refusal(answer):
            return {"llm_score": 0, "llm_reasoning": "Model refused an answerable question."}
        import anthropic as _a
        client = _a.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
        prompt = f"""Score this financial Q&A answer 0-3:
3=Correct, well-cited, complete  2=Mostly correct  1=Partial  0=Wrong/hallucinated/refused

Question: {question}
Expected: {expected_answer}
Answer: {answer}

JSON only: {{"score": <0-3>, "reasoning": "<one sentence>"}}"""
        try:
            resp = client.messages.create(model="claude-haiku-4-5-20251001",
                                          max_tokens=200,
                                          messages=[{"role": "user", "content": prompt}])
            m = re.search(r'\{.*\}', resp.content[0].text.strip(), re.DOTALL)
            if m:
                r = json.loads(m.group())
                return {"llm_score": r.get("score"), "llm_reasoning": r.get("reasoning", "")}
        except Exception as e:
            return {"llm_score": None, "llm_reasoning": f"Judge error: {e}"}
        return {"llm_score": None, "llm_reasoning": "parse error"}

    # ── Define RAGModel locally so weave.Model only activates here ─────────────
    class RAGModel(weave.Model):
        use_reranking: bool = False
        _progress_queue: object = None

        @weave.op()
        def predict(self, question: str) -> dict:
            from src.rag import query as rag_query
            # skip_rewrite=True saves one LLM call per question (~1s each)
            # max_tokens=768 matches local eval — enough for financial answers
            result = rag_query(question, use_reranking=self.use_reranking,
                               skip_rewrite=True, max_tokens=768)
            if self._progress_queue is not None:
                label = "with_reranking" if self.use_reranking else "baseline"
                self._progress_queue.put(f"[{label}] {question[:60]}…")
            return result

    # ── Run evaluation ──────────────────────────────────────────────────────────
    questions = json.loads(QUESTIONS_FILE.read_text())
    dataset = [{"question": q["question"], "expected_answer": q["expected_answer"],
                "answerable": q["answerable"], "category": q["category"]}
               for q in questions]

    evaluation = Evaluation(dataset=dataset,
                            scorers=[refusal_correctness, citation_scorer, llm_judge_scorer])

    models_to_run = [RAGModel(use_reranking=False)]
    if compare_reranking:
        models_to_run.append(RAGModel(use_reranking=True))

    for model in models_to_run:
        model._progress_queue = progress_queue
        label = "with_reranking" if model.use_reranking else "baseline"
        print(f"Running Weave eval: {label} ({len(dataset)} questions)…")
        asyncio.run(evaluation.evaluate(model))

    print(f"\nDone. Compare results at https://wandb.ai — project: {wandb_project}")
