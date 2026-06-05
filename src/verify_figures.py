"""
Sanity-check financial figures in metrics.py against downloaded HTML filings.
Searches for each dollar value in the actual filing text and shows surrounding context.
Run this to confirm accuracy before presenting numbers.
"""
import re
from pathlib import Path
from bs4 import BeautifulSoup

FILINGS_ROOT = Path(__file__).parent.parent / "data" / "filings" / "sec-edgar-filings"

# (ticker, filing_type, value_to_find, label, note_if_tricky)
CHECKS = [
    # ── LLY ───────────────────────────────────────────────────────────────────
    ("LLY", "10-K", "28,318",  "LLY FY2021 revenue",        ""),
    ("LLY", "10-K", "6,431",   "LLY FY2021 SGA",            "from comparative column in FY2022 10-K"),
    ("LLY", "10-K", "6,440",   "LLY FY2022 SGA",            ""),
    ("LLY", "10-K", "7,403",   "LLY FY2023 SGA",            ""),
    ("LLY", "10-K", "11,094",  "LLY FY2024 SGA",            ""),
    ("LLY", "10-K", "28,541",  "LLY FY2022 revenue",        ""),
    ("LLY", "10-K", "34,124",  "LLY FY2023 revenue",        ""),
    ("LLY", "10-K", "45,042",  "LLY FY2024 revenue",        ""),
    ("LLY", "10-K", "5,582",   "LLY FY2021 net income",     ""),
    ("LLY", "10-K", "5,240",   "LLY FY2023 net income",     ""),
    ("LLY", "10-K", "10,590",  "LLY FY2024 net income",     "filing shows 10,590.0"),
    # ── MRK ───────────────────────────────────────────────────────────────────
    ("MRK", "10-K", "48,704",  "MRK FY2021 revenue",        ""),
    ("MRK", "10-K", "59,283",  "MRK FY2022 revenue",        ""),
    ("MRK", "10-K", "60,115",  "MRK FY2023 revenue",        ""),
    ("MRK", "10-K", "64,168",  "MRK FY2024 revenue",        "corrected from 63600"),
    ("MRK", "10-K", "13,049",  "MRK FY2021 net income",     ""),
    ("MRK", "10-K", "14,519",  "MRK FY2022 net income",     ""),
    # MRK FY2023 net income $365M is from GAAP (Prometheus IPR&D charge)
    ("MRK", "10-K", "365",     "MRK FY2023 net income",     "tiny due to Prometheus charge — verify in income statement not revenue table"),
    # ── JNJ ───────────────────────────────────────────────────────────────────
    ("JNJ", "10-K", "93,775",  "JNJ FY2021/FY2022 revenue", "same revenue both years"),
    ("JNJ", "10-K", "85,159",  "JNJ FY2023 revenue",        "post-Kenvue spin-off"),
    ("JNJ", "10-K", "88,821",  "JNJ FY2024 revenue",        ""),
    ("JNJ", "10-K", "20,878",  "JNJ FY2021 net income",     ""),
    ("JNJ", "10-K", "13,446",  "JNJ FY2023 net income",     ""),
]


def search_in_filing(ticker: str, filing_type: str, search_val: str) -> list[tuple[str, str]]:
    """Return [(accession, context_snippet)] where search_val appears."""
    found = []
    ft_dir = FILINGS_ROOT / ticker / filing_type
    if not ft_dir.exists():
        return []
    for acc_dir in sorted(ft_dir.iterdir()):
        html_file = acc_dir / "primary-document.html"
        if not html_file.exists():
            continue
        try:
            html = html_file.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if search_val not in html:
            continue
        soup = BeautifulSoup(html, "lxml")
        plain = soup.get_text(" ")
        idx = plain.find(search_val)
        if idx >= 0:
            ctx = plain[max(0, idx-90):idx+90].replace("\n", " ").strip()
            ctx = re.sub(r"\s{2,}", " ", ctx)
            found.append((acc_dir.name, ctx))
    return found


def run_verification(verbose: bool = True) -> dict:
    print("=" * 72)
    print("Financial Figure Verification — metrics.py vs Downloaded Filings")
    print("=" * 72)

    results = {"passed": [], "failed": [], "warnings": []}

    for ticker, filing_type, value, label, note in CHECKS:
        hits = search_in_filing(ticker, filing_type, value)
        if hits:
            results["passed"].append(label)
            status = "✅"
        else:
            results["failed"].append(label)
            status = "❌"

        print(f"\n{status} {label}  [{value}]" + (f"  ← {note}" if note else ""))
        if verbose:
            for acc, ctx in hits[:1]:
                print(f"   [{acc[:20]}...] {ctx[:120]}")
            if not hits:
                print("   NOT FOUND in any downloaded filing")

    print("\n" + "=" * 72)
    n_pass = len(results["passed"])
    n_fail = len(results["failed"])
    total = n_pass + n_fail
    print(f"Summary: {n_pass}/{total} verified ✅   {n_fail}/{total} not found ❌")
    if n_fail > 0:
        print("NOT FOUND items:")
        for f in results["failed"]:
            print(f"  - {f}")
    print("\nNote: 'NOT FOUND' may mean:")
    print("  1. The filing for that specific year wasn't downloaded")
    print("  2. The value appears with different formatting (e.g. 365.2 vs 365)")
    print("  3. The number in metrics.py is wrong — manual check required")
    return results


if __name__ == "__main__":
    run_verification()
