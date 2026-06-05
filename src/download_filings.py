"""
Download 10-K and 10-Q filings from SEC EDGAR for JNJ, MRK, LLY.
Uses sec-edgar-downloader. Files saved to data/filings/<ticker>/.
"""
import os
from sec_edgar_downloader import Downloader

TICKERS = ["JNJ", "MRK", "LLY"]
FILING_TYPES = ["10-K", "10-Q"]
SAVE_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "filings")


def download_all():
    dl = Downloader("CustomerInsightsAI", "research@example.com", SAVE_DIR)
    for ticker in TICKERS:
        for filing_type in FILING_TYPES:
            limit = 5 if filing_type == "10-K" else 14
            print(f"Downloading {limit}x {filing_type} for {ticker}...")
            dl.get(filing_type, ticker, limit=limit, download_details=True)
    print("Done.")


if __name__ == "__main__":
    download_all()
