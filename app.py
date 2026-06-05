"""
Comparative Financial Analysis Dashboard
Companies: JNJ, MRK, LLY | Data: SEC EDGAR 10-K/10-Q filings
"""
import os
import sys
import json
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

# Load .env if present (dev convenience — production uses real env vars)
_env = Path(__file__).parent / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.split("#")[0].strip().strip('"').strip("'")  # strip inline comments and quotes
        if k:
            os.environ.setdefault(k, v)

from src.metrics import build_metrics_df, get_summary_table, get_cagr, TICKERS, YEARS

st.set_page_config(
    page_title="Pharma Financial Analysis — JNJ | MRK | LLY",
    page_icon="💊",
    layout="wide",
)

TICKER_NAMES = {"JNJ": "Johnson & Johnson", "MRK": "Merck", "LLY": "Eli Lilly"}
COLORS = {"JNJ": "#E63946", "MRK": "#457B9D", "LLY": "#2A9D8F"}


@st.cache_data
def get_df():
    return build_metrics_df()


@st.cache_data
def get_summary():
    return get_summary_table()


@st.cache_resource(show_spinner="Loading RAG index…")
def get_rag_index():
    """
    Pre-warm the RAG index at app startup using st.cache_resource.
    Called once per session — subsequent calls return the cached index instantly.
    With vector_store shipped in the repo, this takes ~3 seconds (load from disk).
    """
    from src.rag import build_index
    return build_index()


# Pre-warm on every app load so RAG Q&A and Material Changes are instant
get_rag_index()


# ── Sidebar ───────────────────────────────────────────────────────────────────
st.sidebar.title("💊 Pharma Dashboard")
st.sidebar.markdown("**Companies:** JNJ · MRK · LLY")
st.sidebar.markdown("**Source:** SEC EDGAR 10-K / 10-Q")
st.sidebar.markdown("**Period:** FY2021 – FY2025")
st.sidebar.divider()
page = st.sidebar.radio("Navigate", ["Overview", "Financial Metrics", "Material Changes", "RAG Q&A", "Evaluation"])

df = get_df()

# ── Overview ──────────────────────────────────────────────────────────────────
if page == "Overview":
    st.title("JNJ · MRK · LLY — Comparative Analysis")
    st.caption("All figures from SEC EDGAR 10-K filings, FY2021–FY2025. Derived metrics traceable to source.")

    # ── Top-line headline callouts ──────────────────────────────────────────
    h1, h2, h3 = st.columns(3)
    h1.success("**LLY** Revenue nearly doubled in 3 years (+59%). GLP-1 inflection hit in 2023.")
    h2.error("**MRK** Net income dropped 97% in 2023 — one-time $10.2B Prometheus IPR&D charge, not operating weakness.")
    h3.info("**JNJ** Steady +4.1% CAGR post-Kenvue spin-off. Pharma + MedTech core intact.")

    st.divider()

    # ── FY2024 Snapshot table — split into two rows to avoid horizontal scroll ──
    from src.metrics import RAW_DATA
    st.subheader("FY2025 Snapshot")

    # † = derived (not an explicit subtotal on the IS face)
    DERIVED = {"JNJ": ["Op Margin †", "Gross Margin"], "MRK": ["Op Margin †", "Gross Margin †"], "LLY": ["Op Margin †", "Gross Margin †"]}
    snap_rows = []
    for ticker in TICKERS:
        d = RAW_DATA[ticker][2025]
        op_label = f"{round(d['operating_income']/d['revenue']*100,1)}% †" if ticker != "JNJ" else f"{round(d['operating_income']/d['revenue']*100,1)}% †"
        gp_label = f"{round(d['gross_profit']/d['revenue']*100,1)}%" if ticker == "JNJ" else f"{round(d['gross_profit']/d['revenue']*100,1)}% †"
        ni_label = f"{round(d['net_income']/d['revenue']*100,1)}%" + (" ※" if ticker == "JNJ" else "")
        snap_rows.append({
            "Company": ticker,
            "Revenue ($M)": f"{d['revenue']:,}",
            "Op Margin": op_label,
            "Net Margin": ni_label,
            "Gross Margin": gp_label,
            "D/E Ratio": f"{round(d['total_debt']/d['total_equity'],2)}x",
            "FCF ($M)": f"{d['cfo']-d['capex']:,}",
            "R&D % Rev": f"{round(d['r_and_d']/d['revenue']*100,1)}%",
            "Rev CAGR 21-25": f"{get_cagr(ticker, 'revenue')}%",
        })
    snap_df = pd.DataFrame(snap_rows).set_index("Company")
    st.dataframe(snap_df, width="stretch")
    st.caption(
        "Source: SEC EDGAR 10-K FY2025. JNJ on continuing-ops basis (Kenvue excluded).  \n"
        "† Derived by subtraction — not an explicit subtotal on the income statement face (MRK, LLY format).  \n"
        "※ JNJ FY2025 net income includes ~$7.2B non-recurring Other income gain; operating income excludes it."
    )

    st.divider()

    # ── Revenue chart with event annotations ───────────────────────────────
    st.subheader("Revenue Trend (FY2021–2025)")
    fig = go.Figure()
    for ticker in TICKERS:
        tdf = df[df["ticker"] == ticker]
        fig.add_trace(go.Scatter(
            x=tdf["year"], y=tdf["revenue"],
            mode="lines+markers", name=TICKER_NAMES[ticker],
            line=dict(color=COLORS[ticker], width=3),
        ))

    # Annotate key events directly on the chart
    fig.add_annotation(x=2023, y=34124, text="Mounjaro<br>launch", showarrow=True,
                       arrowhead=2, ax=40, ay=-40, font=dict(size=10, color=COLORS["LLY"]))
    fig.add_annotation(x=2023, y=60115, text="Prometheus<br>IPR&D charge", showarrow=True,
                       arrowhead=2, ax=50, ay=30, font=dict(size=10, color=COLORS["MRK"]))
    fig.add_annotation(x=2023, y=85159, text="Kenvue<br>spin-off", showarrow=True,
                       arrowhead=2, ax=-50, ay=-40, font=dict(size=10, color=COLORS["JNJ"]))
    fig.add_annotation(x=2025, y=65179, text="Zepbound<br>+Mounjaro", showarrow=True,
                       arrowhead=2, ax=40, ay=-40, font=dict(size=10, color=COLORS["LLY"]))
    fig.add_annotation(x=2025, y=94193, text="Intra-Cellular<br>acquisition", showarrow=True,
                       arrowhead=2, ax=-55, ay=-35, font=dict(size=10, color=COLORS["JNJ"]))

    fig.update_layout(yaxis_title="Revenue ($M)", xaxis_title="Year",
                      legend=dict(orientation="h"), height=420,
                      xaxis=dict(tickmode="linear", tick0=2021, dtick=1))
    st.plotly_chart(fig, width="stretch")
    st.caption("JNJ FY2021/2022 restated to continuing-ops basis (excl. Kenvue). "
               "As-reported FY2022 was $94.9B; restated is $80.0B. Source: FY2023 10-K 3-year statement.")

    # ── Per-company metrics — same metrics for all three, from actual data ───
    st.subheader("Key Metrics by Company")
    ICONS = {"LLY": "🟢", "MRK": "🔵", "JNJ": "🔴"}
    NOTES = {
        "LLY": {"cagr": "GLP-1 driven: +0.8% (2022), +19.6% (2023), +32.0% (2024), +44.7% (2025). Revenue surpassed MRK in 2025."},
        "MRK": {"cagr": "2023 net income depressed by $10.2B Prometheus IPR&D charge (non-recurring)."},
        "JNJ": {"cagr": "Continuing-ops basis throughout. Kenvue consumer health excluded from all years."},
    }
    cols = st.columns(3)
    for col, ticker in zip(cols, ["LLY", "MRK", "JNJ"]):
        d2025 = RAW_DATA[ticker][2025]
        d2021 = RAW_DATA[ticker][2021]
        cagr = get_cagr(ticker, "revenue")
        op_margin_2025 = round(d2025["operating_income"] / d2025["revenue"] * 100, 1)
        op_margin_2021 = round(d2021["operating_income"] / d2021["revenue"] * 100, 1) if d2021["operating_income"] else None
        fcf_2025 = d2025["cfo"] - d2025["capex"]

        with col:
            st.markdown(f"**{ICONS[ticker]} {TICKER_NAMES[ticker]} ({ticker})**")
            st.metric("Revenue CAGR 2021–25", f"{cagr}%",
                      help=NOTES[ticker]["cagr"])
            if op_margin_2021 is not None:
                delta_op = f"{op_margin_2025 - op_margin_2021:+.1f}pp vs 2021"
                st.metric("Op Margin 2025", f"{op_margin_2025}%", delta=delta_op,
                          help="Operating Income / Revenue. Comparable across all three companies.")
            else:
                st.metric("Op Margin 2025", f"{op_margin_2025}%",
                          help="Operating Income / Revenue. 2021 baseline not available on continuing-ops basis.")
            st.metric("FCF 2025", f"${fcf_2025/1000:.1f}B",
                      help=f"CFO ${d2025['cfo']/1000:.1f}B − Capex ${d2025['capex']/1000:.1f}B")

# ── Financial Metrics ─────────────────────────────────────────────────────────
elif page == "Financial Metrics":
    st.title("Financial Metrics Deep Dive")

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["Margins", "Revenue Growth", "Leverage & FCF", "R&D Intensity", "Cost Structure", "Quarterly"])

    with tab1:
        st.subheader("Profit Margins Over Time")
        metric = st.selectbox("Margin", ["gross_margin_pct", "operating_margin_pct", "net_margin_pct"],
                              format_func=lambda x: x.replace("_pct", "").replace("_", " ").title())
        fig = px.line(df, x="year", y=metric, color="ticker",
                      color_discrete_map=COLORS,
                      labels={"ticker": "Company", metric: "Margin (%)"},
                      markers=True, height=420)
        fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)

        # Annotate the JNJ FY2021/2022 operating margin data gap on the chart
        if metric == "operating_margin_pct":
            fig.add_annotation(
                x=2021, y=2,
                text="JNJ FY2021–2022<br>op. income N/A<br>(Kenvue restatement)",
                showarrow=True,
                arrowhead=2,
                arrowcolor=COLORS["JNJ"],
                font=dict(size=10, color=COLORS["JNJ"]),
                bgcolor="rgba(255,255,255,0.8)",
                bordercolor=COLORS["JNJ"],
                borderwidth=1,
                ax=50, ay=-40,
            )

        st.plotly_chart(fig, width="stretch")
        st.caption(
            "Formula: Gross Margin = Gross Profit / Revenue × 100. Operating Margin = Operating Income / Revenue × 100.  \n"
            "† MRK and LLY FY2025 derived by subtraction — not explicit IS subtotals. "
            "Calibrated uncertainty: MRK ±1.4pp (restructuring reclassification risk); "
            "LLY ±0.9pp (Other-net $571M in FY2025 excluded from op. income).  \n"
            "‡ JNJ FY2021/2022 operating income not available on continuing-ops basis after Kenvue spin-off restatement — "
            "FY2023 10-K 3-year comparative statement does not include an operating income subtotal for those years.  \n"
            "※ JNJ FY2025 net margin includes ~$7.2B non-recurring Other income; "
            "adjusted net margin ex-gain ≈ **14.5%** vs reported 28.5%."
        )

        with st.expander("Derived figure calibration detail"):
            st.markdown("""
| Company | FY2025 Op Margin (reported) | Uncertainty source | Range |
|---|---|---|---|
| **LLY** | 40.4% | Other-net ($571M) classified as non-op — if reclassified as operating, op income = $25,731M | **39.5%–40.4%** |
| **MRK** | 32.6% | Restructuring ($889M) — if excluded from op. expenses (non-recurring treatment), op income = $22,107M | **32.6%–34.0%** |
| **JNJ** | 26.8% | Explicit IS subtotal — no derivation uncertainty | **26.8% (exact)** |

Net margin calibration (JNJ FY2025):
- Reported net margin: **28.5%** (includes $7.2B one-time Other income)
- Adjusted (ex one-time gain, ~$7,321M pre-tax): net income ≈ $26,804 − $7,321 × (1 − 0.21) ≈ **$21,021M → ~22.3%**
- This is an approximation; the exact tax rate on this item is not separately disclosed.
            """)

        st.subheader("2023 Notable: Merck Operating Margin Collapse")
        st.markdown("""
        Merck's operating margin fell from **24.5%** (2022) to **9.4%** (2023),
        driven by a **$10.2B in-process R&D charge** for the Prometheus Biosciences acquisition.
        Management commentary (10-K FY2023 MD&A): *"The charge represents the fair value of the
        acquired IPR&D assets which have not yet received regulatory approval."*
        This is a non-cash, non-recurring item — operating performance excluding this charge remained healthy.
        """)

    with tab2:
        st.subheader("Year-over-Year Revenue Growth (%)")
        yoy_df = df.dropna(subset=["revenue_yoy_pct"])
        fig = px.bar(yoy_df, x="year", y="revenue_yoy_pct", color="ticker",
                     barmode="group", color_discrete_map=COLORS,
                     labels={"revenue_yoy_pct": "YoY Growth (%)", "ticker": "Company"},
                     height=420)
        fig.add_hline(y=0, line_dash="dash", line_color="gray")
        fig.update_xaxes(tickmode="linear", tick0=2022, dtick=1)
        st.plotly_chart(fig, width="stretch")
        st.caption("Formula: (Revenue_t / Revenue_{t-1} - 1) × 100. Source: annual 10-K filings.")

        cagr_data = [{"Company": t, "CAGR 2021-25 (%)": get_cagr(t)} for t in TICKERS]
        st.dataframe(pd.DataFrame(cagr_data).set_index("Company"), width="stretch")
        st.caption("CAGR = (Revenue_2025 / Revenue_2021)^(1/4) - 1")

    with tab3:
        st.subheader("Debt-to-Equity Ratio")
        fig = px.line(df, x="year", y="de_ratio", color="ticker",
                      color_discrete_map=COLORS, markers=True, height=380,
                      labels={"de_ratio": "D/E Ratio", "ticker": "Company"})
        fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
        st.plotly_chart(fig, width="stretch")
        st.caption("Formula: Total Debt / Total Equity. LLY's high D/E reflects aggressive acquisition financing.")

        st.subheader("Free Cash Flow ($M)")
        fig = px.bar(df, x="year", y="free_cash_flow", color="ticker",
                     barmode="group", color_discrete_map=COLORS, height=380,
                     labels={"free_cash_flow": "FCF ($M)", "ticker": "Company"})
        fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
        st.plotly_chart(fig, width="stretch")
        st.caption("Formula: FCF = Operating Cash Flow − Capital Expenditures. Source: Cash Flow Statement.")

    with tab4:
        st.subheader("R&D Spending as % of Revenue")
        fig = px.bar(df, x="year", y="rd_pct_revenue", color="ticker",
                     barmode="group", color_discrete_map=COLORS, height=400,
                     labels={"rd_pct_revenue": "R&D / Revenue (%)", "ticker": "Company"})
        fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
        st.plotly_chart(fig, width="stretch")
        st.caption("MRK 2023 spike: Prometheus in-process R&D ($10.2B) included in R&D expense per 10-K.")

        st.subheader("R&D Absolute Spending ($M)")
        fig = px.line(df, x="year", y="r_and_d", color="ticker",
                      color_discrete_map=COLORS, markers=True, height=380,
                      labels={"r_and_d": "R&D ($M)", "ticker": "Company"})
        fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
        st.plotly_chart(fig, width="stretch")

    with tab5:
        st.subheader("Cost Structure & Capital Efficiency")

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**COGS as % of Revenue**")
            fig = px.line(df, x="year", y="cogs_pct_revenue", color="ticker",
                          color_discrete_map=COLORS, markers=True, height=320,
                          labels={"cogs_pct_revenue": "COGS / Revenue (%)", "ticker": "Company"})
            fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
            st.plotly_chart(fig, width="stretch")
            st.caption("LLY COGS% declining: GLP-1 drugs carry higher margins than legacy portfolio.")

        with col2:
            st.markdown("**SG&A as % of Revenue**")
            fig = px.line(df, x="year", y="sga_pct_revenue", color="ticker",
                          color_discrete_map=COLORS, markers=True, height=320,
                          labels={"sga_pct_revenue": "SG&A / Revenue (%)", "ticker": "Company"})
            fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
            st.plotly_chart(fig, width="stretch")
            st.caption("MRK maintains lower SG&A% (~17%) vs JNJ (~26%) — different channel mix.")

        col3, col4 = st.columns(2)
        with col3:
            st.markdown("**Interest Coverage Ratio (EBIT / Interest Expense)**")
            fig = px.bar(df, x="year", y="interest_coverage", color="ticker",
                         barmode="group", color_discrete_map=COLORS, height=320,
                         labels={"interest_coverage": "Coverage (x)", "ticker": "Company"})
            fig.add_hline(y=3, line_dash="dash", line_color="red",
                          annotation_text="3x min (distress threshold)")
            fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
            st.plotly_chart(fig, width="stretch")
            st.info(
                "**Why values are missing — disclosure limitations, not data errors:**\n\n"
                "- **MRK (all years):** Interest expense is not separately disclosed on the income statement face — "
                "it is bundled inside \"Other (income)/expense, net\" per Merck's longstanding format. "
                "Coverage ratio cannot be computed without the interest line item.\n\n"
                "- **JNJ FY2021/FY2022:** Operating income on continuing-ops basis is not available from "
                "the FY2023 10-K 3-year restatement — JNJ only restated revenue, gross profit, and net income "
                "on a continuing-ops basis, not the full P&L. Coverage shown from FY2023 onwards only.",
                icon="ℹ️"
            )

        with col4:
            st.markdown("**Return on Equity vs Return on Assets**")
            col4a, col4b = st.columns(2)
            with col4a:
                roe_fig = px.line(df, x="year", y="roe_pct", color="ticker",
                                  color_discrete_map=COLORS, markers=True, height=280,
                                  labels={"roe_pct": "ROE (%)", "ticker": "Company"},
                                  title="Return on Equity")
                roe_fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
                st.plotly_chart(roe_fig, width="stretch")
                st.caption("Formula: Net Income / Total Equity. LLY ROE is inflated (~80-100%) due to very small equity base.")
            with col4b:
                roic_fig = px.line(df, x="year", y="roic_pct", color="ticker",
                                   color_discrete_map=COLORS, markers=True, height=280,
                                   labels={"roic_pct": "ROIC (%)", "ticker": "Company"},
                                   title="Return on Invested Capital")
                roic_fig.update_xaxes(tickmode="linear", tick0=2021, dtick=1)
                st.plotly_chart(roic_fig, width="stretch")
                st.caption("Formula: Net Income / (Total Debt + Total Equity). "
                           "⚠️ Approximate ROIC (uses book capital, not NOPAT) — total assets not extracted from filings.")

    with tab6:
        st.subheader("Quarterly Revenue & Net Income (2023–2025)")
        st.info(
            "**Coverage:** Q3 2023 only (Q1/Q2 2023 10-Qs not downloaded — "
            "reason: sec-edgar-downloader limit was set to 8; would require re-run with limit=14). "
            "Full Q1–Q3 2025 verified from 10-Q filings; Q4 derived (FY annual − Q1+Q2+Q3) for all years.",
            icon="ℹ️"
        )

        # One-time item warnings surfaced from quarterly_metrics
        from src.quarterly_metrics import build_quarterly_df, ONE_TIME_FLAGS
        qdf = build_quarterly_df()

        flagged = [(t, y, q, msg) for (t, y, q), msg in ONE_TIME_FLAGS.items()]
        if flagged:
            with st.expander(f"⚠️ {len(flagged)} quarters contain one-time items that distort NI comparability"):
                for t, y, q, msg in sorted(flagged):
                    st.markdown(f"- **{t} {y} {q}:** {msg}")

        metric_q = st.selectbox("Metric", ["revenue", "net_income", "net_margin_pct"],
                                format_func=lambda x: {"revenue": "Revenue ($M)",
                                                        "net_income": "Net Income ($M)",
                                                        "net_margin_pct": "Net Margin (%)"}[x])
        fig = go.Figure()
        for ticker in TICKERS:
            tqdf = qdf[qdf["ticker"] == ticker].sort_values("sort_key")
            for _, row in tqdf.iterrows():
                is_derived = row["derived"]
                has_flag = bool(row.get("one_time_flag"))
                opacity = 0.45 if is_derived else 1.0
                bar_color = COLORS[ticker]
                label = f"{row[metric_q]:,.0f} (est.)" if is_derived else f"{row[metric_q]:,.0f}"
                bar_text = "DERIVED" if is_derived else ("⚠️" if has_flag else None)
                hover = (
                    f"<b>{TICKER_NAMES[ticker]}</b><br>{row['period']}<br>Value: {label}"
                    + ("<br><i>Derived: Annual − (Q1+Q2+Q3)</i>" if is_derived else "")
                    + (f"<br>⚠️ {row['one_time_flag']}" if has_flag else "")
                    + "<extra></extra>"
                )
                fig.add_trace(go.Bar(
                    x=[row["period"]], y=[row[metric_q]],
                    name=TICKER_NAMES[ticker],
                    marker_color=bar_color,
                    opacity=opacity,
                    text=[bar_text] if bar_text else [None],
                    textposition="outside",
                    textfont=dict(size=9, color="gray"),
                    hovertemplate=hover,
                    showlegend=False,
                ))
        for ticker in TICKERS:
            fig.add_trace(go.Bar(x=[None], y=[None], name=TICKER_NAMES[ticker],
                                 marker_color=COLORS[ticker], showlegend=True))
        fig.add_trace(go.Bar(x=[None], y=[None], name="Q4 Derived (Annual − Q1+Q2+Q3)",
                             marker_color="lightgray", showlegend=True))
        fig.update_layout(barmode="group", height=520, xaxis_title="Quarter",
                          legend=dict(orientation="h"))
        st.plotly_chart(fig, width="stretch")

        st.caption(
            "Faded bars = Q4 derived. ⚠️ = one-time item distorts NI (hover for detail).  \n"
            "JNJ continuing ops only (excl. Kenvue). LLY Q3 2023 NI = −$57M (IPR&D charges).  \n"
            "JNJ Q1 2025 NI $10,999M includes ~$7.3B non-recurring Other income gain."
        )

        with st.expander("Source accessions & notes"):
            src_df = qdf[["ticker","period","revenue","net_income","accession","note","one_time_flag"]].copy()
            st.dataframe(src_df, width="stretch")

# ── Material Changes ──────────────────────────────────────────────────────────
elif page == "Material Changes":
    st.title("Material Changes & Management Narrative")
    st.markdown(
        "Automatically detects metric movements exceeding materiality thresholds "
        "(SEC 5% revenue rule; ±3pp margins; ±0.3x D/E), then retrieves management "
        "commentary from the corresponding 10-K MD&A via RAG."
    )

    from src.narrative_linker import detect_material_changes, get_narrative_for_alert, THRESHOLDS

    with st.expander("Thresholds used"):
        import pandas as pd
        th_df = pd.DataFrame([
            {"Metric": k, "Threshold": f"±{v}{'pp' if 'pct' in k or k=='de_ratio' else '%'}"}
            for k, v in THRESHOLDS.items()
        ])
        st.dataframe(th_df, width="stretch")
        st.caption("Revenue/FCF: % change. Margins & D/E: absolute point change. Based on SEC materiality guidance.")

    alerts = detect_material_changes(df)
    if not alerts:
        st.info("No material changes detected.")
    else:
        ticker_filter = st.multiselect("Filter by company", ["JNJ", "MRK", "LLY"],
                                       default=["JNJ", "MRK", "LLY"])
        alerts = [a for a in alerts if a["ticker"] in ticker_filter]

        st.markdown(f"**{len(alerts)} material changes detected** — sorted by severity (largest move relative to threshold first)")

        for alert in alerts:
            severity = alert.get("severity", 1)
            if severity >= 5:
                sev_tag = "🔴 Critical"
            elif severity >= 2:
                sev_tag = "🟠 High"
            else:
                sev_tag = "🟡 Moderate"
            with st.expander(
                f"{sev_tag} | **{alert['ticker']}** {alert['year']} — {alert['label']}: {alert['change_str']}"
            ):
                col1, col2 = st.columns(2)
                col1.metric(f"{alert['year']-1}", alert['prior_value'])
                col2.metric(str(alert['year']), alert['current_value'],
                            delta=alert['change_str'])

                if st.button("Fetch management narrative", key=f"btn_{alert['ticker']}_{alert['year']}_{alert['metric']}"):
                    with st.spinner("Retrieving from MD&A..."):
                        try:
                            from src.rag import query as rag_query
                            get_rag_index()  # already cached, instant
                            narrative = get_narrative_for_alert(alert, rag_query)
                            st.markdown("**Management commentary:**")
                            st.markdown(narrative)
                        except Exception as e:
                            st.error(str(e))
                st.caption(f"RAG query: *{alert['rag_question']}*")

# ── RAG Q&A ───────────────────────────────────────────────────────────────────
elif page == "RAG Q&A":
    st.title("Ask the Filings")
    st.markdown("Natural-language Q&A over SEC EDGAR 10-K/10-Q filings for JNJ, MRK, LLY.")
    st.caption("45 filings · ~2,100 chunks · Source-cited answers. Index loads from disk on repeat visits.")

    example_qs = [
        "",
        "What drove Eli Lilly's revenue growth in 2024 and 2025?",
        "Which company had the highest operating margin in 2025, and why?",
        "How did Merck explain the Prometheus Biosciences acquisition charge in 2023?",
        "Compare free cash flow across JNJ, MRK, and LLY in 2025.",
        "What does management cite as the primary risk to Eli Lilly's GLP-1 revenue outlook?",
        "What was JNJ's R&D spending in 2024 and 2025 after the Kenvue spin-off?",
    ]
    question = st.selectbox(
        "Question — choose an example or type your own below",
        example_qs,
        index=0,
    )
    custom = st.text_input("Or type a custom question", placeholder="e.g. What was LLY's gross margin in 2024?")
    if custom:
        question = custom

    use_reranking = st.toggle(
        "Enable reranking",
        value=False,
        help="Cross-encoder reranks retrieved chunks for better precision. Adds ~0.5-1s latency. Use Weave eval to compare vs baseline."
    )

    if st.button("Ask", type="primary") and question:
        try:
            import json as _json
            from src.rag import query_stream, build_index

            # Index loads from disk in seconds on repeat runs.
            # First-time build embeds 3,646 chunks locally (~2-3 min, one-time only).
            get_rag_index()  # already cached at startup, instant

            st.subheader("Answer")
            status_placeholder = st.empty()
            answer_placeholder = st.empty()

            tokens = []
            metadata = None

            for chunk in query_stream(question, use_reranking=use_reranking):
                if chunk.startswith("STATUS:"):
                    status_placeholder.caption(chunk[7:].strip())
                elif chunk.startswith("META:"):
                    metadata = _json.loads(chunk[5:])
                    status_placeholder.empty()
                else:
                    tokens.append(chunk)
                    answer_placeholder.markdown("".join(tokens) + "▌")

            # Final render without cursor
            answer_placeholder.markdown("".join(tokens))

            if metadata:
                verification = metadata.get("verification", {})
                prog = verification.get("programmatic_check", {})
                if verification.get("issues"):
                    st.warning(f"⚠️ Number check flagged: {verification['issues']}")
                if prog.get("verified_numbers"):
                    with st.expander("✅ Numbers verified against Layer 1 data"):
                        for v in prog["verified_numbers"]:
                            st.markdown(f"- {v}")

                with st.expander("Sources & Metadata"):
                    st.markdown(f"**Query rewritten to:** *{metadata['rewritten_query']}*")
                    for src in metadata.get("sources", []):
                        st.markdown(
                            f"- **{src['source']}** (score: {src['score']})  \n"
                            f"  [{src['url']}]({src['url']})"
                        )

        except Exception as e:
            st.error(f"Error: {e}")

# ── Evaluation ────────────────────────────────────────────────────────────────
elif page == "Evaluation":
    st.title("RAG Evaluation Framework")
    st.markdown("16 labeled questions across factual, computed, narrative, comparison, and unanswerable (incl. soft traps).")

    results_file = os.path.join(os.path.dirname(__file__), "eval", "results.json")

    col1, col2 = st.columns([2, 1])
    with col2:
        st.markdown("**Local Eval** (saves results.json)")
        if st.button("Run Local Evaluation", type="primary"):
            from src.rag import query as rag_query
            from src.evaluator import run_evaluation
            import queue, threading, time

            try:
                get_rag_index()  # already cached, instant

                with open(os.path.join(os.path.dirname(__file__), "eval", "questions.json")) as f:
                    questions_total = len(json.load(f))

                prog_bar = st.progress(0, text=f"Starting evaluation… (0/{questions_total})")
                table_placeholder = st.empty()
                result_box = [None]
                error_box = [None]
                done_evt = threading.Event()
                q: queue.Queue = queue.Queue()

                def _progress(completed, total, latest):
                    q.put((completed, total, latest))

                def _run():
                    try:
                        result_box[0] = run_evaluation(rag_query, max_workers=4,
                                                       progress_callback=_progress)
                    except Exception as e:
                        error_box[0] = e
                    finally:
                        done_evt.set()

                threading.Thread(target=_run, daemon=True).start()

                live_rows = []
                while not done_evt.is_set() or not q.empty():
                    try:
                        completed, total, latest = q.get(timeout=0.3)
                        status = "✅" if (latest.get("answerable") and not latest.get("refused")) or \
                                        (not latest.get("answerable") and latest.get("refused")) else "⚠️"
                        live_rows.append({
                            "ID": latest["id"],
                            "Status": status,
                            "Answerable": "✅" if latest.get("answerable") else "❌",
                            "Refused": "✅" if latest.get("refused") else "❌",
                            "Has Citation": "✅" if latest.get("has_citation") else "❌",
                            "Answer (truncated)": latest.get("actual", "")[:80],
                        })
                        prog_bar.progress(completed / total,
                                          text=f"Running… {completed}/{total} questions")
                        table_placeholder.dataframe(
                            pd.DataFrame(live_rows).set_index("ID"), width="stretch"
                        )
                    except queue.Empty:
                        pass

                if error_box[0]:
                    st.error(f"{error_box[0]}")
                else:
                    prog_bar.progress(1.0, text=f"Done! {questions_total}/{questions_total} questions")
                    st.success("✅ Evaluation complete")
                    st.rerun()
            except Exception as e:
                st.error(f"{e}")

        st.divider()
        st.markdown("**W&B Weave Eval** (LLM-as-judge + traces)")
        wandb_project = st.text_input("W&B Project", value="pharma-rag-eval")
        compare_reranking = st.toggle(
            "A/B compare reranking",
            value=True,
            help="Runs baseline + reranking model side-by-side. Compare llm_score in Weave to decide if reranking latency is worth it."
        )
        if st.button("Run Weave Evaluation"):
            try:
                import wandb, queue as _wq, threading as _wt, time as _wt2
                from src.evaluator import run_weave_evaluation
                get_rag_index()
                # Resolve entity: prefer env var, else ask wandb API after login
                entity = os.environ.get("WANDB_ENTITY", "")
                if not entity:
                    try:
                        import wandb as _wandb_api
                        entity = _wandb_api.Api().default_entity or ""
                    except Exception:
                        entity = ""

                with open(os.path.join(os.path.dirname(__file__), "eval", "questions.json")) as _f:
                    _n_qs = len(json.load(_f))
                n_runs = 2 if compare_reranking else 1
                total_weave = _n_qs * n_runs
                weave_q: _wq.Queue = _wq.Queue()
                weave_error = [None]
                weave_done = _wt.Event()

                def _weave_run():
                    try:
                        run_weave_evaluation(wandb_project,
                                             compare_reranking=compare_reranking,
                                             progress_queue=weave_q)
                    except Exception as e:
                        weave_error[0] = e
                    finally:
                        weave_done.set()

                _wt.Thread(target=_weave_run, daemon=True).start()

                weave_prog = st.progress(0, text=f"Starting Weave evaluation… (0/{total_weave})")
                weave_status = st.empty()
                completed_w = 0
                while not weave_done.is_set() or not weave_q.empty():
                    try:
                        msg = weave_q.get(timeout=0.5)
                        completed_w += 1
                        weave_prog.progress(min(completed_w / total_weave, 1.0),
                                            text=f"Weave eval… {completed_w}/{total_weave} predictions")
                        weave_status.caption(f"Last: {msg}")
                    except _wq.Empty:
                        pass

                if weave_error[0]:
                    st.error(f"{weave_error[0]}")
                else:
                    weave_prog.progress(1.0, text="Done!")
                    weave_status.empty()
                    if entity:
                        project_url = f"https://wandb.ai/{entity}/{wandb_project}/weave/evaluations"
                    else:
                        project_url = f"https://wandb.ai/home"
                    st.success("✅ Weave evaluation complete!")
                    st.markdown(f"**[Open results in W&B Weave →]({project_url})**")
                    if not entity:
                        st.warning("Could not resolve W&B entity — set `WANDB_ENTITY=your-username` in .env for a direct link.", icon="⚠️")
                    st.info("In Weave: go to **Evaluations** tab (not Traces) to see llm_score comparison.", icon="ℹ️")
                    if compare_reranking:
                        st.info("Compare `baseline` vs `with_reranking` runs in Weave — look at llm_score distribution to decide if reranking is worth the latency.", icon="📊")
            except Exception as e:
                st.error(f"{e}")

    with col1:
        if os.path.exists(results_file):
            with open(results_file) as f:
                summary = json.load(f)

            m1, m2, m3 = st.columns(3)
            m1.metric("Answer Rate (answerable Qs)", f"{summary['answer_rate']}%")
            m2.metric("Citation Rate", f"{summary['citation_rate_on_answered']}%")
            m3.metric("Hallucination Rate", f"{summary['hallucination_rate']}%",
                      help="% of unanswerable questions where model invented an answer")

            if summary.get("run_at"):
                st.caption(f"Last run: {summary['run_at']}")

            st.divider()
            rows = []
            for r in summary["results"]:
                rows.append({
                    "ID": r.get("id", "?"),
                    "Category": r.get("category", "—"),
                    "Answerable": "✅" if r.get("answerable") else "❌",
                    "Refused": "✅" if r.get("refused") else "❌",
                    "Has Citation": "✅" if r.get("has_citation") else "❌",
                    "Answer (truncated)": r.get("actual", "")[:120],
                })
            st.dataframe(pd.DataFrame(rows).set_index("ID"), width="stretch")

            # Show history if available
            history_file = os.path.join(os.path.dirname(__file__), "eval", "results_history.jsonl")
            if os.path.exists(history_file):
                with open(history_file) as f:
                    lines = f.read().strip().splitlines()
                if len(lines) > 1:
                    with st.expander(f"📈 Run history ({len(lines)} runs)"):
                        hist_rows = [json.loads(l) for l in lines]
                        hist_df = pd.DataFrame(hist_rows)[["run_at", "answer_rate", "citation_rate_on_answered", "hallucination_rate"]]
                        hist_df.columns = ["Run At (UTC)", "Answer Rate %", "Citation Rate %", "Hallucination Rate %"]
                        st.dataframe(hist_df, width="stretch")
        else:
            st.info("No evaluation results yet. Run the evaluation to see results.")

    st.divider()
    st.subheader("Question Set")
    with open(os.path.join(os.path.dirname(__file__), "eval", "questions.json")) as f:
        qs = json.load(f)
    for q in qs:
        tag = "✅ Answerable" if q["answerable"] else "❌ Unanswerable"
        st.markdown(f"**{q['id']}** `{q['category']}` {tag}  \n*Q: {q['question']}*  \nExpected: {q['expected_answer']}")
        st.divider()
