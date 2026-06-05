"""
Automatic quant-to-narrative linkage.
Detects material metric changes (using SEC-standard thresholds) and
retrieves relevant management commentary via RAG.
"""
from src.metrics import build_metrics_df

# Thresholds based on SEC materiality guidance and pharma industry norms
THRESHOLDS = {
    "revenue_yoy_pct":       5.0,   # SEC 5% materiality rule
    "operating_margin_pct":  3.0,   # 3pp margin swing is notable in pharma
    "net_margin_pct":        3.0,
    "gross_margin_pct":      2.0,
    "de_ratio":              0.3,   # 0.3x leverage change
    "rd_pct_revenue":        2.0,   # 2pp R&D intensity shift
    "free_cash_flow":       15.0,   # 15% FCF change (computed as % of prior year)
}

METRIC_LABELS = {
    "revenue_yoy_pct":      "Revenue growth",
    "operating_margin_pct": "Operating margin",
    "net_margin_pct":       "Net margin",
    "gross_margin_pct":     "Gross margin",
    "de_ratio":             "Debt-to-equity ratio",
    "rd_pct_revenue":       "R&D as % of revenue",
    "free_cash_flow":       "Free cash flow",
}

METRIC_QUESTIONS = {
    "revenue_yoy_pct":      "What drove the change in {ticker}'s revenue in {year}? What does management say in the MD&A?",
    "operating_margin_pct": "Why did {ticker}'s operating margin change significantly in {year}? Cite MD&A or risk factors.",
    "net_margin_pct":       "What caused {ticker}'s net income margin shift in {year}? Include any one-time items management mentioned.",
    "gross_margin_pct":     "What explains the gross margin change for {ticker} in {year}?",
    "de_ratio":             "What drove the change in {ticker}'s leverage (debt-to-equity) in {year}?",
    "rd_pct_revenue":       "Why did {ticker}'s R&D spending as a percentage of revenue change in {year}?",
    "free_cash_flow":       "What explains the free cash flow change for {ticker} in {year}?",
}


def detect_material_changes(df=None) -> list[dict]:
    """
    Return list of material metric changes across all tickers and years.
    Each item: {ticker, year, metric, value, prior_value, change, threshold, label}
    """
    if df is None:
        df = build_metrics_df()

    alerts = []
    for ticker in df["ticker"].unique():
        tdf = df[df["ticker"] == ticker].sort_values("year")
        for i in range(1, len(tdf)):
            curr = tdf.iloc[i]
            prev = tdf.iloc[i - 1]
            year = int(curr["year"])

            for metric, threshold in THRESHOLDS.items():
                curr_val = curr.get(metric)
                prev_val = prev.get(metric)
                if curr_val is None or prev_val is None:
                    continue
                try:
                    curr_val = float(curr_val)
                    prev_val = float(prev_val)
                except (TypeError, ValueError):
                    continue
                import math
                if math.isnan(curr_val) or math.isnan(prev_val):
                    continue

                if metric == "free_cash_flow":
                    if prev_val == 0:
                        continue
                    change = abs((curr_val - prev_val) / prev_val * 100)
                    direction = "increased" if curr_val > prev_val else "decreased"
                    change_str = f"{direction} by {change:.1f}%"
                else:
                    change = curr_val - prev_val
                    if abs(change) < threshold:
                        continue
                    direction = "↑" if change > 0 else "↓"
                    unit = "pp" if "pct" in metric or metric == "de_ratio" else "%"
                    change_str = f"{direction}{abs(change):.1f}{unit}"

                if metric != "free_cash_flow" and abs(change) < threshold:
                    continue

                alerts.append({
                    "ticker": ticker,
                    "year": year,
                    "metric": metric,
                    "label": METRIC_LABELS[metric],
                    "current_value": round(curr_val, 2),
                    "prior_value": round(prev_val, 2),
                    "change": round(change if metric != "free_cash_flow" else (curr_val - prev_val), 2),
                    "change_str": change_str,
                    "threshold": threshold,
                    "rag_question": METRIC_QUESTIONS[metric].format(ticker=ticker, year=year),
                })

    # Compute severity score: how many multiples of threshold did the change exceed?
    for a in alerts:
        if a["metric"] == "free_cash_flow":
            # change is already a % for FCF
            a["severity"] = abs(a["change"]) / a["threshold"]
        else:
            a["severity"] = abs(a["change"]) / a["threshold"]

    # Sort by severity descending (biggest moves first)
    return sorted(alerts, key=lambda x: x["severity"], reverse=True)


def get_narrative_for_alert(alert: dict, query_fn) -> str:
    """Fetch management commentary for a detected material change."""
    result = query_fn(alert["rag_question"])
    return result.get("answer", "No narrative found.")
