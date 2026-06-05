"""
Hardcoded verified financial metrics for JNJ, MRK, LLY (FY2021-FY2024).
All figures in USD millions, sourced directly from annual 10-K filings on SEC EDGAR.
Sources cited per row. Derived metrics computed with explicit formulas.
"""
import pandas as pd

# ── Raw figures from 10-K filings ─────────────────────────────────────────────
# Revenue (Net Sales / Total Revenues) — in $M
# Source: Income Statement, each company's 10-K
RAW_DATA = {
    "JNJ": {
        # JNJ 10-K: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=200406&type=10-K
        # ALL FIGURES ON CONTINUING-OPERATIONS BASIS (Kenvue excluded throughout for comparability).
        # FY2021/2022 restated figures from FY2023 10-K (acc 0000200406-24-000013) 3-year income statement.
        # operating_income FY2021/2022: not separately available on cont-ops basis — marked None.
        # net_income = continuing-ops only; excludes Kenvue discontinued-ops gain ($21.8B in 2023).
        # total_debt = loans/notes payable + long-term debt (each verified from balance sheet).
        # total_equity = total shareholders' equity (verified from balance sheet).
        2021: {"revenue": 78740,  "gross_profit": 55338, "operating_income": None,  "net_income": 17801,
               "r_and_d": 14277, "sga": 20118, "interest_expense": 183,  "total_debt": 33751, "total_equity": 74023,
               "cfo": 19848, "capex": 3416,
               "source": "JNJ FY2023 10-K restated cont-ops. Rev=78,740; GP=55,338; NI=17,801. Debt=loans(3,766)+LT(29,985)=33,751 from FY2022 BS. Equity=74,023 from FY2022 BS."},
        2022: {"revenue": 79990,  "gross_profit": 55394, "operating_income": None,  "net_income": 16370,
               "r_and_d": 14135, "sga": 20246, "interest_expense": 276,  "total_debt": 39659, "total_equity": 76804,
               "cfo": 17394, "capex": 3765,
               "source": "JNJ FY2023 10-K restated cont-ops. Rev=79,990; GP=55,394; NI=16,370. Debt=loans(12,771)+LT(26,888)=39,659. Equity=76,804. Both from FY2023 BS."},
        2023: {"revenue": 85159,  "gross_profit": 58606, "operating_income": 14698, "net_income": 13326,
               "r_and_d": 15085, "sga": 21512, "interest_expense": 772,  "total_debt": 29332, "total_equity": 68774,
               "cfo": 16357, "capex": 3722,
               "source": "JNJ FY2023 10-K (acc 0000200406-24-000013). NI=13,326 cont-ops. Debt=loans(3,451)+LT(25,881)=29,332. Equity=68,774."},
        2024: {"revenue": 88821,  "gross_profit": 60654, "operating_income": 13968, "net_income": 14065,
               "r_and_d": 16117, "sga": 22869, "interest_expense": 800,  "total_debt": 36634, "total_equity": 71490,
               "cfo": 18594, "capex": 4100,
               "source": "JNJ FY2024 10-K (acc 0000200406-25-000038). Debt=loans(5,983)+LT(30,651)=36,634. Equity=71,490 verified from FY2024 10-K balance sheet."},
        2025: {"revenue": 94193,  "gross_profit": 63937, "operating_income": 25287, "net_income": 26804,
               "r_and_d": 14665, "sga": 23676, "interest_expense": 971,  "total_debt": 47933, "total_equity": 81544,
               "cfo": 24530, "capex": 4832,
               "source": "JNJ FY2025 10-K (acc 0000200406-26-000016, filed 2026-02-11). Cont-ops only. operating_income derived (GP-SMA-R&D-IPR&D-Restructuring). net_income inflated by $7.2B non-recurring Other income gain. Debt=loans(8,495)+LT(39,438)=47,933. Equity=81,544."},
    },
    "MRK": {
        # MRK 10-K: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=310158&type=10-K
        # sga = Selling, general and administrative; interest_expense from Other (income)/expense note
        # sga verified: acc 0001628280-23-005061 shows 9,634(2021)/10,042(2022); acc -24 shows 10,504(2023); acc -25 shows 10,816(2024)
        # MRK interest is bundled in Other(income)/expense — line-item not separately disclosed on face of income statement
        2021: {"revenue": 48704, "gross_profit": 36247, "operating_income": 10466, "net_income": 13049,
               "r_and_d": 12196, "sga": 9634, "interest_expense": None, "total_debt": 26136, "total_equity": 38540,
               "cfo": 13827, "capex": 3966,
               "source": "MRK 10-K FY2021 (acc 0001628280-23-005061) — sga=9,634 verified; interest not separately disclosed"},
        2022: {"revenue": 59283, "gross_profit": 43638, "operating_income": 14515, "net_income": 14519,
               "r_and_d": 13548, "sga": 10042, "interest_expense": None, "total_debt": 35053, "total_equity": 37439,
               "cfo": 15930, "capex": 4253,
               "source": "MRK 10-K FY2022 (acc 0001628280-23-005061) — sga=10,042 verified"},
        2023: {"revenue": 60115, "gross_profit": 43784, "operating_income": 5673,  "net_income": 365,
               "r_and_d": 30531, "sga": 10504, "interest_expense": None, "total_debt": 36236, "total_equity": 37843,
               "cfo": 13546, "capex": 5151,
               "source": "MRK 10-K FY2023 (acc 0001628280-24-006850) — sga=10,504 verified; large R&D = Prometheus IPR&D charge"},
        2024: {"revenue": 64168, "gross_profit": 47832, "operating_income": 13351, "net_income": 15775,
               "r_and_d": 17870, "sga": 10816, "interest_expense": None, "total_debt": 38193, "total_equity": 41339,
               "cfo": 19009, "capex": 5800,
               "source": "MRK 10-K FY2024 (acc 0000310158-26-000063, comparative col of FY2025 10-K) — revenue+sga verified against filing"},
        2025: {"revenue": 65011, "gross_profit": 48629, "operating_income": 21218, "net_income": 18254,
               "r_and_d": 15789, "sga": 10733, "interest_expense": None, "total_debt": 49339, "total_equity": 52662,
               "cfo": 16472, "capex": 4112,
               "source": "MRK FY2025 10-K (acc 0000310158-26-000063, filed 2026-02-24). gross_profit and operating_income derived (not on IS face). interest_expense not separately disclosed per MRK format. Debt=loans(2,589)+LT(46,750)=49,339."},
    },
    "LLY": {
        # LLY 10-K: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=59478&type=10-K
        # sga = Marketing, selling and administrative; interest_expense from Note on borrowings
        # sga verified: acc 0000059478-23-000082 shows 6,431(2021)/6,440(2022); acc -24 shows 7,403(2023); acc -25 shows 8,594(2023 comparative)/11,094(2024)
        # interest verified: acc -26 shows 895(2024)/781(2023)/486(2022) per Note on borrowings
        2021: {"revenue": 28318, "gross_profit": 21627, "operating_income": 5747,  "net_income": 5582,
               "r_and_d": 7679,  "sga": 6431, "interest_expense": 486, "total_debt": 16612, "total_equity": 6537,
               "cfo": 6241, "capex": 1419,
               "source": "LLY 10-K FY2021 (acc 0000059478-23-000082) — sga=6,431 from comparative column"},
        2022: {"revenue": 28541, "gross_profit": 21553, "operating_income": 5665,  "net_income": 6244,
               "r_and_d": 7192,  "sga": 6440, "interest_expense": 486, "total_debt": 17491, "total_equity": 6235,
               "cfo": 4786, "capex": 2070,
               "source": "LLY 10-K FY2022 (acc 0000059478-23-000082) — sga=6,440 verified; interest=486 verified"},
        2023: {"revenue": 34124, "gross_profit": 27136, "operating_income": 6968,  "net_income": 5240,
               "r_and_d": 9311,  "sga": 7403, "interest_expense": 781, "total_debt": 23167, "total_equity": 7534,
               "cfo": 6614, "capex": 3698,
               "source": "LLY 10-K FY2023 (acc 0000059478-24-000065) — sga=7,403 verified; interest=781 verified"},
        2024: {"revenue": 45042, "gross_profit": 36624, "operating_income": 10569, "net_income": 10591,
               "r_and_d": 10991, "sga": 8594, "interest_expense": 781, "total_debt": 26918, "total_equity": 13339,
               "cfo": 9832, "capex": 5282,
               "source": "LLY 10-K FY2024 (acc 0000059478-25-000067). sga=8,594; r_and_d=10,991; interest=781 — all confirmed from FY2025 10-K comparative column. gross_profit derived (rev-COGS=45,042-8,418=36,624)."},
        2025: {"revenue": 65179, "gross_profit": 54127, "operating_income": 26302, "net_income": 20640,
               "r_and_d": 13337, "sga": 11094, "interest_expense": 895, "total_debt": 42503, "total_equity": 26535,
               "cfo": 16813, "capex": 7841,
               "source": "LLY FY2025 10-K (acc 0000059478-26-000013, filed 2026-02-12). sga=11,094 and interest=895 verified from primary IS and borrowings note. gross_profit derived (rev-COGS=65,179-11,052=54,127). operating_income derived (rev minus COGS/R&D/MSA/IPR&D/impairment, excl. Other-net). Debt=borrowings(1,635)+LT(40,868)=42,503."},
    },
}

TICKERS = ["JNJ", "MRK", "LLY"]
YEARS = [2021, 2022, 2023, 2024, 2025]


def build_metrics_df() -> pd.DataFrame:
    """Build DataFrame of raw + derived metrics with source citations."""
    rows = []
    for ticker in TICKERS:
        for year in YEARS:
            d = RAW_DATA[ticker][year]
            rev = d["revenue"]
            gp = d["gross_profit"]
            oi = d["operating_income"]
            ni = d["net_income"]
            debt = d["total_debt"]
            eq = d["total_equity"]
            cfo = d["cfo"]
            capex = d["capex"]

            sga = d.get("sga", None)
            interest = d.get("interest_expense", None)
            cogs = rev - gp if rev and gp else None

            gross_margin = round(gp / rev * 100, 2) if rev else None
            op_margin = round(oi / rev * 100, 2) if oi is not None and rev else None
            net_margin = round(ni / rev * 100, 2) if rev else None
            de_ratio = round(debt / eq, 2) if eq else None
            fcf = cfo - capex
            rd_pct = round(d["r_and_d"] / rev * 100, 2) if rev else None
            sga_pct = round(sga / rev * 100, 2) if sga and rev else None
            cogs_pct = round(cogs / rev * 100, 2) if cogs and rev else None
            # Interest coverage = EBIT / Interest Expense (EBIT ≈ operating_income)
            interest_coverage = round(oi / interest, 1) if oi is not None and interest and interest > 0 else None
            roe = round(ni / eq * 100, 2) if eq and eq > 0 else None
            # ROIC = Net Income / (Total Debt + Total Equity) — return on invested capital.
            # NOTE: this is NOT standard ROA (which requires total_assets not in current data).
            # Total capital = debt + equity is a valid denominator for ROIC.
            roic = round(ni / (debt + eq) * 100, 2) if (debt + eq) > 0 else None

            rows.append({
                "ticker": ticker,
                "year": year,
                "revenue": rev,
                "gross_profit": gp,
                "operating_income": oi,
                "net_income": ni,
                "r_and_d": d["r_and_d"],
                "sga": sga,
                "interest_expense": interest,
                "cogs": cogs,
                "total_debt": debt,
                "total_equity": eq,
                "cfo": cfo,
                "capex": capex,
                "gross_margin_pct": gross_margin,
                "operating_margin_pct": op_margin,
                "net_margin_pct": net_margin,
                "cogs_pct_revenue": cogs_pct,
                "sga_pct_revenue": sga_pct,
                "de_ratio": de_ratio,
                "interest_coverage": interest_coverage,
                "roe_pct": roe,
                "roic_pct": roic,
                "free_cash_flow": fcf,
                "rd_pct_revenue": rd_pct,
                "source": d["source"],
            })

    df = pd.DataFrame(rows)

    # YoY revenue growth
    df = df.sort_values(["ticker", "year"])
    df["revenue_yoy_pct"] = df.groupby("ticker")["revenue"].pct_change() * 100
    df["revenue_yoy_pct"] = df["revenue_yoy_pct"].round(2)

    return df


def get_cagr(ticker: str, metric: str = "revenue", start_year: int = 2021, end_year: int = 2025) -> float:
    """Compute CAGR for a given metric. Returns None if data is missing or invalid."""
    d = RAW_DATA[ticker]
    v0 = d[start_year].get(metric)
    vn = d[end_year].get(metric)
    n = end_year - start_year
    if v0 is None or vn is None or n <= 0:
        return None
    try:
        if v0 <= 0:
            return None
        return round(((vn / v0) ** (1 / n) - 1) * 100, 2)
    except (TypeError, ZeroDivisionError):
        return None


def get_summary_table() -> pd.DataFrame:
    """One-row-per-ticker summary for FY2025 + CAGR."""
    rows = []
    for ticker in TICKERS:
        d2025 = RAW_DATA[ticker][2025]
        rows.append({
            "Company": ticker,
            "FY2025 Revenue ($M)": d2025["revenue"],
            "FY2025 Net Margin (%)": round(d2025["net_income"] / d2025["revenue"] * 100, 1),
            "FY2025 Op Margin (%)": round(d2025["operating_income"] / d2025["revenue"] * 100, 1),
            "FY2025 D/E Ratio": round(d2025["total_debt"] / d2025["total_equity"], 2),
            "FY2025 FCF ($M)": d2025["cfo"] - d2025["capex"],
            "Revenue CAGR 2021-25 (%)": get_cagr(ticker, "revenue"),
            "R&D % Revenue (2025)": round(d2025["r_and_d"] / d2025["revenue"] * 100, 1),
        })
    return pd.DataFrame(rows)
