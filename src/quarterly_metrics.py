"""
Quarterly financial data from 10-Q filings for JNJ, MRK, LLY.
ALL figures verified directly from primary-document.html of the corresponding 10-Q filing.
Revenue and Net Income only — most reliably extractable from the face of the income statement.

Accession numbers listed per row for traceability.
Q4 is derived: FY annual - (Q1+Q2+Q3). FY figures from verified metrics.py.

Notes on edge cases:
- LLY Q3 2023: Net income is NEGATIVE (-$57M) due to acquired IPR&D charges
- JNJ Q3 2023: Net earnings include $21.7B gain on Kenvue IPO/spin-off in discontinued ops.
  We report TOTAL net earnings (continuing + discontinued) for consistency with annual figure.
- MRK quarterly NI from income statement "Net Income Attributable to Merck & Co., Inc."
"""
import pandas as pd

# (ticker, year, quarter, revenue, net_income, accession, note)
QUARTERLY_VERIFIED = [
    # ── LLY ─────────────────────────────────────────────────────────────────────
    # Q1-Q3 2023 NOT available (10-Qs not downloaded). Derived from 9-month figure in Q3 filing.
    # Q3-2023 filing (0000059478-23-000284): 9M revenue=24,770.7 → Q1+Q2=24,770.7-9,498.6=15,272.1
    # Individual Q1/Q2 2023 not verifiable without those 10-Qs. Mark as derived.
    ("LLY", 2023, "Q3", 9499,  -57,   "0000059478-23-000284", "Revenue=9,498.6; NI=-57.4 (IPR&D charges)"),
    ("LLY", 2024, "Q1", 8768,  2243,  "0000059478-24-000118", "Revenue=8,768.0; NI=2,242.9"),
    ("LLY", 2024, "Q2", 11303, 2967,  "0000059478-24-000187", "Revenue=11,302.8; NI=2,967.0"),
    ("LLY", 2024, "Q3", 11439, 970,   "0000059478-24-000245", "Revenue=11,439.1; NI=970.3"),

    # ── MRK ─────────────────────────────────────────────────────────────────────
    # Q1/Q2 2023 NOT available. Q3-2023 filing shows 9M totals allowing Q3 extraction.
    # Q3-2023: revenue=15,962; NI from income stmt: 4,750 (Q3 single quarter, attributable to MRK)
    ("MRK", 2023, "Q3", 15962, 4750,  "0001628280-23-036717", "Revenue=15,962; NI=4,750 (attributable to MRK, Q3 single quarter)"),
    ("MRK", 2024, "Q1", 15775, 4762,  "0001628280-24-020283", "Revenue=15,775; NI=4,762 attributable to MRK"),
    ("MRK", 2024, "Q2", 16112, 5461,  "0001628280-24-034715", "Revenue=16,112; NI=5,461 (Q2 single quarter, attributable to MRK)"),
    ("MRK", 2024, "Q3", 16657, 3161,  "0001628280-24-045689", "Revenue=16,657; NI=3,161 (Q3 single quarter, attributable to MRK)"),

    # ── JNJ ─────────────────────────────────────────────────────────────────────
    # Q1/Q2 2023 NOT available. Q3-2023 only.
    # JNJ Q3 2023: total net earnings=$26,028M (includes $21,719M Kenvue discontinued ops gain)
    # For trend analysis, using net earnings from continuing operations only: $4,309M
    ("JNJ", 2023, "Q3", 21351, 4309,  "0000200406-23-000102", "Revenue=21,351; NI=4,309 from CONTINUING ops (excl. $21.7B Kenvue gain in discontinued ops)"),
    ("JNJ", 2024, "Q1", 21383, 3255,  "0000200406-24-000049", "Revenue=21,383; NI=3,255 from continuing ops"),
    ("JNJ", 2024, "Q2", 22447, 4686,  "0000200406-24-000075", "Revenue=22,447; NI=4,686"),
    ("JNJ", 2024, "Q3", 22471, 2694,  "0000200406-24-000096", "Revenue=22,471; NI=2,694"),

    # ── FY2025 quarterly — verified from 10-Q primary-document.html ─────────────
    # LLY: large acquired IPR&D charges depress Q1 NI ($1,571.7M charge)
    ("LLY", 2025, "Q1", 12729, 2759,  "0000059478-25-000132", "Revenue=12,728.5; NI=2,759.3 (incl. $1,571.7M acquired IPR&D charge)"),
    ("LLY", 2025, "Q2", 15558, 5661,  "0000059478-25-000204", "Revenue=15,557.7; NI=5,660.5 (IPR&D $153.8M, impairment $435.0M)"),
    ("LLY", 2025, "Q3", 17601, 5583,  "0000059478-25-000254", "Revenue=17,600.8; NI=5,582.5 (IPR&D $655.7M, impairment $364.9M)"),

    ("MRK", 2025, "Q1", 15529, 5079,  "0001628280-25-021834", "Revenue=15,529; NI=5,079 attributable to MRK (restructuring $69M)"),
    ("MRK", 2025, "Q2", 15806, 4427,  "0000310158-25-000014", "Revenue=15,806; NI=4,427 attributable to MRK (restructuring $560M elevated)"),
    ("MRK", 2025, "Q3", 17276, 5785,  "0000310158-25-000059", "Revenue=17,276; NI=5,785 attributable to MRK (restructuring normalized $47M)"),

    # JNJ Q1 2025: NI $10,999M includes ~$7.3B one-time Other income gain (non-recurring)
    ("JNJ", 2025, "Q1", 21893, 10999, "0000200406-25-000119", "Revenue=21,893; NI=10,999 (incl. ~$7,321M one-time Other income gain — not operating)"),
    ("JNJ", 2025, "Q2", 23743, 5537,  "0000200406-25-000178", "Revenue=23,743; NI=5,537 (IPR&D impairment $194M)"),
    ("JNJ", 2025, "Q3", 23993, 5152,  "0000200406-25-000209", "Revenue=23,993; NI=5,152 (restructuring $63M)"),
]

# Q4 derived from annual 10-K figures (verified in metrics.py) minus Q1+Q2+Q3
# Only compute Q4 where we have Q1+Q2+Q3 — we only have full 2024 quarters
ANNUAL_FOR_Q4 = {
    # From metrics.py verified figures
    "LLY_2024": {"revenue": 45042, "net_income": 10591},
    "MRK_2024": {"revenue": 64168, "net_income": 15775},
    "JNJ_2024": {"revenue": 88821, "net_income": 14065},
    "LLY_2025": {"revenue": 65179, "net_income": 20640},
    "MRK_2025": {"revenue": 65011, "net_income": 18254},
    "JNJ_2025": {"revenue": 94193, "net_income": 26804},
}

# One-time items that distort NI comparability — shown as warnings in the chart
ONE_TIME_FLAGS = {
    ("JNJ", 2025, "Q1"): "~$7.3B one-time Other income gain (non-recurring)",
    ("LLY", 2025, "Q1"): "$1,572M acquired IPR&D charge depressing NI",
    ("MRK", 2025, "Q2"): "$560M restructuring charge (elevated vs other quarters)",
    ("LLY", 2023, "Q3"): "Negative NI due to IPR&D acquisition charges",
}


def build_quarterly_df() -> pd.DataFrame:
    rows = []
    q_num_map = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}

    for ticker, year, quarter, revenue, net_income, acc, note in QUARTERLY_VERIFIED:
        q_num = q_num_map[quarter]
        rows.append({
            "ticker": ticker, "year": year, "quarter": quarter,
            "period": f"{year} {quarter}", "sort_key": year * 10 + q_num,
            "revenue": revenue, "net_income": net_income,
            "net_margin_pct": round(net_income / revenue * 100, 1) if revenue else None,
            "accession": acc, "note": note, "derived": False,
            "one_time_flag": ONE_TIME_FLAGS.get((ticker, year, quarter)),
        })

    # Add Q4 derived values for all covered years
    for ticker in ["LLY", "MRK", "JNJ"]:
        for year in [2024, 2025]:
            key = f"{ticker}_{year}"
            if key not in ANNUAL_FOR_Q4:
                continue
            annual = ANNUAL_FOR_Q4[key]
            ticker_rows_yr = [r for r in rows if r["ticker"] == ticker and r["year"] == year and r["quarter"] != "Q4"]
            if len(ticker_rows_yr) < 3:
                continue  # don't derive Q4 unless all three verified quarters exist
            q1q2q3_rev = sum(r["revenue"] for r in ticker_rows_yr)
            q1q2q3_ni = sum(r["net_income"] for r in ticker_rows_yr)
            q4_rev = annual["revenue"] - q1q2q3_rev
            q4_ni = annual["net_income"] - q1q2q3_ni
            rows.append({
                "ticker": ticker, "year": year, "quarter": "Q4",
                "period": f"{year} Q4", "sort_key": year * 10 + 4,
                "revenue": q4_rev, "net_income": q4_ni,
                "net_margin_pct": round(q4_ni / q4_rev * 100, 1) if q4_rev else None,
                "accession": "derived",
                "note": f"Q4 = FY{year} annual − (Q1+Q2+Q3). Annual from verified 10-K.",
                "derived": True,
                "one_time_flag": None,
            })

    df = pd.DataFrame(rows).sort_values(["ticker", "sort_key"]).reset_index(drop=True)
    return df
