"""
Comprehensive verification framework. Run this after ANY change to metrics.py or quarterly_metrics.py.
Five layers of checks:
  1. Text search  — number exists in the source filing HTML
  2. Formula check — internal accounting identities hold
  3. Cross-filing  — prior-year comparatives are consistent across filings
  4. Quarterly sum — Q1+Q2+Q3+Q4 == annual 10-K figure
  5. Reasonableness — margins/ratios within plausible pharma ranges
"""
from pathlib import Path
from bs4 import BeautifulSoup
import re

FILINGS_ROOT = Path(__file__).parent.parent / "data" / "filings" / "sec-edgar-filings"

PASS = "✅"
FAIL = "❌"
WARN = "⚠️ "

results = []


def check(name: str, passed: bool, detail: str = "", warn_only: bool = False):
    symbol = PASS if passed else (WARN if warn_only else FAIL)
    results.append((symbol, name, detail))
    print(f"  {symbol} {name}" + (f"  →  {detail}" if detail else ""))


def find_in_filing(ticker: str, filing_type: str, accession: str, value: str) -> str:
    """Return surrounding context if value found, else empty string."""
    f = FILINGS_ROOT / ticker / filing_type / accession / "primary-document.html"
    if not f.exists():
        return ""
    try:
        html = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""
    if value not in html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    t = soup.get_text(" ")
    idx = t.find(value)
    if idx < 0:
        return ""
    ctx = t[max(0, idx - 80):idx + 80]
    return re.sub(r"\s{2,}", " ", ctx).strip()


# ─────────────────────────────────────────────────────────────────────────────
def layer1_text_search():
    """Verify each key figure exists in its source filing."""
    print("\n── Layer 1: Text Search in Source Filings ──")

    checks = [
        # (ticker, filing_type, accession, value, label)
        ("JNJ", "10-K", "0000200406-23-000016", "93,775", "JNJ FY2021 revenue"),
        ("JNJ", "10-K", "0000200406-23-000016", "94,943", "JNJ FY2022 revenue"),
        ("JNJ", "10-K", "0000200406-24-000013", "85,159", "JNJ FY2023 revenue"),
        ("JNJ", "10-K", "0000200406-25-000038", "88,821", "JNJ FY2024 revenue"),
        ("JNJ", "10-K", "0000200406-23-000016", "24,659", "JNJ FY2021 SGA"),
        ("JNJ", "10-K", "0000200406-23-000016", "24,765", "JNJ FY2022 SGA"),
        ("JNJ", "10-K", "0000200406-24-000013", "21,512", "JNJ FY2023 SGA"),
        ("JNJ", "10-K", "0000200406-25-000038", "22,869", "JNJ FY2024 SGA"),
        ("MRK", "10-K", "0001628280-23-005061", "48,704", "MRK FY2021 revenue"),
        ("MRK", "10-K", "0001628280-23-005061", "59,283", "MRK FY2022 revenue"),
        ("MRK", "10-K", "0001628280-24-006850", "60,115", "MRK FY2023 revenue"),
        ("MRK", "10-K", "0000310158-26-000063", "64,168", "MRK FY2024 revenue"),
        ("MRK", "10-K", "0001628280-23-005061", "9,634",  "MRK FY2021 SGA"),
        ("MRK", "10-K", "0001628280-23-005061", "10,042", "MRK FY2022 SGA"),
        ("MRK", "10-K", "0001628280-24-006850", "10,504", "MRK FY2023 SGA"),
        ("MRK", "10-K", "0000310158-26-000063", "10,816", "MRK FY2024 SGA"),
        ("LLY", "10-K", "0000059478-23-000082", "28,318", "LLY FY2021 revenue"),
        ("LLY", "10-K", "0000059478-23-000082", "28,541", "LLY FY2022 revenue"),
        ("LLY", "10-K", "0000059478-24-000065", "34,124", "LLY FY2023 revenue"),
        ("LLY", "10-K", "0000059478-25-000067", "45,042", "LLY FY2024 revenue"),
        ("LLY", "10-K", "0000059478-23-000082", "6,431",  "LLY FY2021 SGA"),
        ("LLY", "10-K", "0000059478-23-000082", "6,440",  "LLY FY2022 SGA"),
        ("LLY", "10-K", "0000059478-24-000065", "7,403",  "LLY FY2023 SGA"),
        # FY2024 SGA/R&D must be verified in the FY2024 10-K itself, not a later filing.
        # LLY FY2024 10-K reports in $M with one decimal: 8,593.8 and 10,990.6.
        # RAW_DATA stores rounded integers (8,594 and 10,991) — rounding is correct.
        # Search for the truncated integer prefix that appears in both the decimal and rounded forms.
        ("LLY", "10-K", "0000059478-25-000067", "8,593",  "LLY FY2024 SGA (own FY2024 10-K, reported as 8,593.8)"),
        ("LLY", "10-K", "0000059478-25-000067", "10,990", "LLY FY2024 R&D (own FY2024 10-K, reported as 10,990.6)"),
        # FY2025 figures — verified in own 10-K
        ("LLY", "10-K", "0000059478-26-000013", "65,179", "LLY FY2025 revenue"),
        ("LLY", "10-K", "0000059478-26-000013", "11,094", "LLY FY2025 SGA"),
        ("LLY", "10-K", "0000059478-26-000013", "13,337", "LLY FY2025 R&D"),
        ("LLY", "10-K", "0000059478-26-000013", "20,640", "LLY FY2025 net income"),
        # MRK FY2025
        ("MRK", "10-K", "0000310158-26-000063", "65,011", "MRK FY2025 revenue"),
        ("MRK", "10-K", "0000310158-26-000063", "18,254", "MRK FY2025 net income"),
        ("MRK", "10-K", "0000310158-26-000063", "10,733", "MRK FY2025 SGA"),
        ("MRK", "10-K", "0000310158-26-000063", "15,789", "MRK FY2025 R&D"),
        # JNJ FY2025
        ("JNJ", "10-K", "0000200406-26-000016", "94,193", "JNJ FY2025 revenue"),
        ("JNJ", "10-K", "0000200406-26-000016", "26,804", "JNJ FY2025 net income"),
        ("JNJ", "10-K", "0000200406-26-000016", "23,676", "JNJ FY2025 SGA"),
        ("JNJ", "10-K", "0000200406-26-000016", "14,665", "JNJ FY2025 R&D"),
        # Quarterly revenue
        ("LLY", "10-Q", "0000059478-23-000284", "9,498",  "LLY Q3-2023 revenue"),
        ("LLY", "10-Q", "0000059478-24-000118", "8,768",  "LLY Q1-2024 revenue"),
        ("LLY", "10-Q", "0000059478-24-000187", "11,302", "LLY Q2-2024 revenue"),
        ("LLY", "10-Q", "0000059478-24-000245", "11,439", "LLY Q3-2024 revenue"),
        ("MRK", "10-Q", "0001628280-23-036717", "15,962", "MRK Q3-2023 revenue"),
        ("MRK", "10-Q", "0001628280-24-020283", "15,775", "MRK Q1-2024 revenue"),
        ("MRK", "10-Q", "0001628280-24-034715", "16,112", "MRK Q2-2024 revenue"),
        ("MRK", "10-Q", "0001628280-24-045689", "16,657", "MRK Q3-2024 revenue"),
        ("JNJ", "10-Q", "0000200406-23-000102", "21,351", "JNJ Q3-2023 revenue"),
        ("JNJ", "10-Q", "0000200406-24-000049", "21,383", "JNJ Q1-2024 revenue"),
        ("JNJ", "10-Q", "0000200406-24-000075", "22,447", "JNJ Q2-2024 revenue"),
        ("JNJ", "10-Q", "0000200406-24-000096", "22,471", "JNJ Q3-2024 revenue"),
        # JNJ continuing-ops restated figures (from FY2023 10-K 3-year statement)
        ("JNJ", "10-K", "0000200406-24-000013", "78,740", "JNJ FY2021 revenue cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "79,990", "JNJ FY2022 revenue cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "55,338", "JNJ FY2021 gross profit cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "55,394", "JNJ FY2022 gross profit cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "17,801", "JNJ FY2021 NI cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "16,370", "JNJ FY2022 NI cont-ops"),
        ("JNJ", "10-K", "0000200406-24-000013", "13,326", "JNJ FY2023 NI cont-ops"),
        # JNJ balance sheet - debt and equity
        ("JNJ", "10-K", "0000200406-23-000016", "74,023", "JNJ FY2021 equity"),
        ("JNJ", "10-K", "0000200406-23-000016", "76,804", "JNJ FY2022 equity"),
        ("JNJ", "10-K", "0000200406-24-000013", "68,774", "JNJ FY2023 equity"),
        ("JNJ", "10-K", "0000200406-25-000038", "71,490", "JNJ FY2024 equity"),
        ("JNJ", "10-K", "0000200406-23-000016", "29,985", "JNJ FY2021 LT debt"),
        ("JNJ", "10-K", "0000200406-24-000013", "25,881", "JNJ FY2023 LT debt"),
        ("JNJ", "10-K", "0000200406-25-000038", "30,651", "JNJ FY2024 LT debt"),
        # Quarterly net income
        ("LLY", "10-Q", "0000059478-24-000118", "2,242",  "LLY Q1-2024 NI"),
        ("LLY", "10-Q", "0000059478-24-000187", "2,967",  "LLY Q2-2024 NI"),
        ("LLY", "10-Q", "0000059478-24-000245", "970.3",  "LLY Q3-2024 NI"),
        ("MRK", "10-Q", "0001628280-24-020283", "4,762",  "MRK Q1-2024 NI (attributable)"),
        ("MRK", "10-Q", "0001628280-24-034715", "5,461",  "MRK Q2-2024 NI"),
        ("MRK", "10-Q", "0001628280-24-045689", "3,161",  "MRK Q3-2024 NI"),
        ("JNJ", "10-Q", "0000200406-24-000049", "3,255",  "JNJ Q1-2024 NI"),
        ("JNJ", "10-Q", "0000200406-24-000075", "4,686",  "JNJ Q2-2024 NI"),
        ("JNJ", "10-Q", "0000200406-24-000096", "2,694",  "JNJ Q3-2024 NI"),
    ]

    passed = failed = 0
    for ticker, ft, acc, val, label in checks:
        ctx = find_in_filing(ticker, ft, acc, val)
        ok = bool(ctx)
        check(label, ok, ctx[:80] if ok else f"NOT FOUND in {acc}")
        if ok:
            passed += 1
        else:
            failed += 1
    print(f"\n  Layer 1 result: {passed}/{passed+failed} verified")
    return failed


# ─────────────────────────────────────────────────────────────────────────────
def layer2_formula_check():
    """Internal accounting identity checks."""
    print("\n── Layer 2: Formula / Identity Checks ──")
    from src.metrics import RAW_DATA

    fail_count = 0
    for ticker in ["JNJ", "MRK", "LLY"]:
        prev_sga = None
        prev_rd = None
        for year in [2021, 2022, 2023, 2024, 2025]:
            d = RAW_DATA[ticker][year]
            rev = d["revenue"]
            gp = d["gross_profit"]
            oi = d["operating_income"]
            rd = d["r_and_d"]
            sga = d.get("sga")

            # Check 1: Revenue - COGS = Gross Profit
            cogs = rev - gp
            check(f"{ticker} {year}: COGS = Rev - GP ({cogs:,}M)", cogs > 0,
                  f"Rev={rev:,} GP={gp:,}")

            # Check 2: GP - SGA - R&D residual should be >= OpInc (other charges only go downward)
            # Hard-fail only if residual < 0 (SGA+R&D > GP — almost certainly a data error)
            # Warn if residual < OpInc (other items would need to be negative — unusual)
            if sga and oi is not None:
                residual = gp - sga - rd
                clearly_wrong = residual < 0
                check(f"{ticker} {year}: GP-SGA-R&D={residual:,}M >= 0 (hard fail if negative)",
                      not clearly_wrong, f"GP={gp:,} SGA={sga:,} R&D={rd:,}", warn_only=False)
                if clearly_wrong:
                    fail_count += 1
                elif residual < oi:
                    check(f"{ticker} {year}: GP-SGA-R&D={residual:,}M >= OpInc={oi:,}M (warn if not)",
                          False, "other operating items appear negative — verify", warn_only=True)

            # Check 3: YoY SGA change should not exceed 40% without explanation
            # (catches wrong-column data entry where adjacent year's value is used)
            if sga and prev_sga:
                yoy_pct = abs(sga - prev_sga) / prev_sga * 100
                sga_ok = yoy_pct <= 40
                check(f"{ticker} {year}: SGA YoY change {yoy_pct:.1f}% <= 40%",
                      sga_ok, f"prev={prev_sga:,} curr={sga:,}", warn_only=not sga_ok)
                if not sga_ok:
                    fail_count += 1

            # Check 4: YoY R&D change should not exceed 60% (MRK 2023 had large IPR&D charge)
            if rd and prev_rd:
                rd_yoy = abs(rd - prev_rd) / prev_rd * 100
                rd_ok = rd_yoy <= 60
                check(f"{ticker} {year}: R&D YoY change {rd_yoy:.1f}% <= 60%",
                      rd_ok, f"prev={prev_rd:,} curr={rd:,}", warn_only=not rd_ok)
                # warn only — MRK 2023 legitimately exceeded this

            # Check 5: FCF > 0
            fcf = d["cfo"] - d["capex"]
            check(f"{ticker} {year}: FCF={fcf:,}M > 0", fcf > 0, warn_only=True)

            prev_sga = sga
            prev_rd = rd

    return fail_count


# ─────────────────────────────────────────────────────────────────────────────
def layer3_cross_filing():
    """
    Cross-filing consistency: the prior-year comparative in year N+1 filing
    should match the current-year figure in year N filing.
    Check revenue (most reliably re-stated number).
    """
    print("\n── Layer 3: Cross-Filing Consistency ──")
    from src.metrics import RAW_DATA

    # (ticker, filing_type, newer_accession, value_from_prior_year, label)
    cross_checks = [
        # JNJ FY2021 revenue should appear as prior year in FY2022 filing
        ("JNJ", "10-K", "0000200406-23-000016", "93,775", "JNJ FY2021 rev in FY2022 filing"),
        # JNJ FY2022: we now use cont-ops 79,990. FY2023 10-K shows 79,990 as prior year (restatement confirmed).
        ("JNJ", "10-K", "0000200406-24-000013", "79,990", "JNJ FY2022 cont-ops rev in FY2023 filing"),
        # JNJ FY2023 revenue should appear in FY2024 filing
        ("JNJ", "10-K", "0000200406-25-000038", "85,159", "JNJ FY2023 rev in FY2024 filing"),
        # MRK FY2022 in FY2023 filing
        ("MRK", "10-K", "0001628280-24-006850", "59,283", "MRK FY2022 rev in FY2023 filing"),
        # MRK FY2023 in FY2024 filing
        ("MRK", "10-K", "0000310158-26-000063", "60,115", "MRK FY2023 rev in FY2024 filing"),
        # LLY FY2022 in FY2023 filing
        ("LLY", "10-K", "0000059478-24-000065", "28,541", "LLY FY2022 rev in FY2023 filing"),
        # LLY FY2023 in FY2024 filing
        ("LLY", "10-K", "0000059478-25-000067", "34,124", "LLY FY2023 rev in FY2024 filing"),
        # LLY FY2024 in FY2025 filing — verifies the comparative column matches our stored value
        ("LLY", "10-K", "0000059478-26-000013", "45,043", "LLY FY2024 rev in FY2025 filing"),
        ("LLY", "10-K", "0000059478-26-000013", "8,594",  "LLY FY2024 SGA in FY2025 filing (comparative)"),
        ("LLY", "10-K", "0000059478-26-000013", "10,991", "LLY FY2024 R&D in FY2025 filing (comparative)"),
        # MRK FY2024 in FY2025 filing
        ("MRK", "10-K", "0000310158-26-000063", "64,168", "MRK FY2024 rev in FY2025 filing"),
        ("MRK", "10-K", "0000310158-26-000063", "10,816", "MRK FY2024 SGA in FY2025 filing (comparative)"),
        # JNJ FY2024 in FY2025 filing
        ("JNJ", "10-K", "0000200406-26-000016", "88,821", "JNJ FY2024 rev in FY2025 filing"),
        # Quarterly: Q3-2023 revenue should appear as prior year in Q3-2024
        ("LLY", "10-Q", "0000059478-24-000245", "9,498",  "LLY Q3-2023 rev in Q3-2024 filing"),
        ("MRK", "10-Q", "0001628280-24-045689", "15,962", "MRK Q3-2023 rev in Q3-2024 filing"),
        ("JNJ", "10-Q", "0000200406-24-000096", "21,351", "JNJ Q3-2023 rev in Q3-2024 filing"),
    ]

    fail_count = 0
    for ticker, ft, acc, val, label in cross_checks:
        ctx = find_in_filing(ticker, ft, acc, val)
        ok = bool(ctx)
        check(label, ok, ctx[:80] if ok else "MISMATCH — possible restatement")
        if not ok:
            fail_count += 1
    return fail_count


# ─────────────────────────────────────────────────────────────────────────────
def layer4_quarterly_sum():
    """Q1+Q2+Q3+Q4 derived == 10-K annual for revenue and net income."""
    print("\n── Layer 4: Quarterly Sum = Annual ──")
    from src.metrics import build_metrics_df
    from src.quarterly_metrics import build_quarterly_df

    df_annual = build_metrics_df()
    df_q = build_quarterly_df()

    fail_count = 0
    for ticker in ["JNJ", "MRK", "LLY"]:
        tq = df_q[df_q["ticker"] == ticker]
        for year in [2024]:  # only 2024 has full quarterly coverage
            year_q = tq[tq["year"] == year]
            if len(year_q) < 4:
                check(f"{ticker} {year}: full quarterly coverage", False,
                      f"Only {len(year_q)} quarters available")
                continue
            q_rev = year_q["revenue"].sum()
            q_ni = year_q["net_income"].sum()
            annual_row = df_annual[(df_annual["ticker"] == ticker) & (df_annual["year"] == year)]
            if annual_row.empty:
                continue
            a_rev = annual_row.iloc[0]["revenue"]
            a_ni = annual_row.iloc[0]["net_income"]
            rev_ok = q_rev == a_rev
            ni_ok = q_ni == a_ni
            check(f"{ticker} {year} revenue sum: {q_rev:,} vs annual {a_rev:,}", rev_ok)
            check(f"{ticker} {year} NI sum: {q_ni:,} vs annual {a_ni:,}", ni_ok)
            if not rev_ok:
                fail_count += 1
            if not ni_ok:
                fail_count += 1
    return fail_count


# ─────────────────────────────────────────────────────────────────────────────
def layer5_reasonableness():
    """Margins and ratios within plausible ranges for large-cap pharma."""
    print("\n── Layer 5: Reasonableness Checks ──")
    from src.metrics import build_metrics_df
    df = build_metrics_df()

    fail_count = 0
    for _, row in df.iterrows():
        t, y = row["ticker"], row["year"]

        # Gross margin: pharma typically 60-85%
        if row["gross_margin_pct"] is not None:
            ok = 50 <= row["gross_margin_pct"] <= 90
            check(f"{t} {y} gross margin {row['gross_margin_pct']}% in [50,90]", ok,
                  warn_only=True)
            if not ok:
                fail_count += 1

        # Net margin: can be negative in acquisition years, but >-20% expected
        if row["net_margin_pct"] is not None:
            ok = -20 <= row["net_margin_pct"] <= 60
            check(f"{t} {y} net margin {row['net_margin_pct']}% in [-20,60]", ok,
                  warn_only=True)
            if not ok:
                fail_count += 1

        # D/E: LLY is highly leveraged but should be <10x
        if row["de_ratio"] is not None:
            ok = 0 < row["de_ratio"] < 10
            check(f"{t} {y} D/E {row['de_ratio']}x in (0,10)", ok, warn_only=True)

        # SGA% of revenue: pharma typically 15-35%
        if row["sga_pct_revenue"] is not None:
            ok = 10 <= row["sga_pct_revenue"] <= 40
            check(f"{t} {y} SGA% {row['sga_pct_revenue']}% in [10,40]", ok, warn_only=True)

    return fail_count


# ─────────────────────────────────────────────────────────────────────────────
def run_all():
    print("=" * 65)
    print("Full Verification Suite — run after any change to metrics files")
    print("=" * 65)

    f1 = layer1_text_search()
    f2 = layer2_formula_check()
    f3 = layer3_cross_filing()
    f4 = layer4_quarterly_sum()
    f5 = layer5_reasonableness()

    total_fail = f1 + f2 + f3 + f4 + f5
    print("\n" + "=" * 65)
    print(f"TOTAL FAILURES: {total_fail}")
    print("Layer breakdown:")
    print(f"  L1 text search:      {f1} failures")
    print(f"  L2 formula checks:   {f2} failures")
    print(f"  L3 cross-filing:     {f3} failures")
    print(f"  L4 quarterly sum:    {f4} failures")
    print(f"  L5 reasonableness:   {f5} warnings")
    if total_fail == 0:
        print("\n✅ All checks passed — safe to present numbers.")
    else:
        print("\n❌ Fix failures before presenting numbers.")
    return total_fail


if __name__ == "__main__":
    run_all()
