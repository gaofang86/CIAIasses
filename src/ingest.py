"""
Parse SEC EDGAR HTML filings into LlamaIndex Documents with rich metadata.
Each document chunk carries: ticker, filing_type, period, accession_number, source_url.
"""
import os
import re
from pathlib import Path
from bs4 import BeautifulSoup
from llama_index.core import Document

FILINGS_ROOT = Path(__file__).parent.parent / "data" / "filings" / "sec-edgar-filings"

EDGAR_BASE = "https://www.sec.gov/Archives/edgar/data"

TICKER_CIK = {
    "JNJ": "200406",
    "MRK": "310158",
    "LLY": "59478",
}


def _extract_period(soup: BeautifulSoup, accession: str) -> str:
    """Best-effort period extraction from filing HTML."""
    for tag in soup.find_all(["p", "td", "span"]):
        text = tag.get_text(" ", strip=True)
        m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+20\d{2}", text)
        if m:
            return m.group(0)
    # fallback: parse accession number date portion isn't reliable, return accession
    return accession[:8]


def load_documents() -> list[Document]:
    docs = []
    for ticker in ["JNJ", "MRK", "LLY"]:
        ticker_dir = FILINGS_ROOT / ticker
        if not ticker_dir.exists():
            continue
        for filing_type in ["10-K", "10-Q"]:
            ft_dir = ticker_dir / filing_type
            if not ft_dir.exists():
                continue
            for accession_dir in sorted(ft_dir.iterdir()):
                html_file = accession_dir / "primary-document.html"
                if not html_file.exists():
                    continue
                accession = accession_dir.name

                # Scope filter: FY2021–FY2025 10-Ks + Q1-Q3 2025 10-Qs.
                # 10-Ks filed in 2026 are FY2025 annual (keep); 10-Qs filed in
                # 2026 would be Q1 2026+ (out of scope).
                filed_year = int(re.search(r'-(\d{2})-', accession).group(1)) if re.search(r'-(\d{2})-', accession) else 99
                if filing_type == "10-Q" and filed_year >= 26:
                    continue  # 10-Qs from 2026 are Q1 2026+, out of scope
                try:
                    html = html_file.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue

                soup = BeautifulSoup(html, "lxml")

                # Remove script/style/head noise
                for tag in soup(["script", "style", "head"]):
                    tag.decompose()

                # Unwrap inline XBRL tags (ix: namespace) — these wrap human-readable
                # text in machine-readable XBRL metadata. unwrap() keeps the text
                # content but removes the tag wrapper, preventing XBRL attribute noise
                # from polluting chunks. Without this, ~20% of chunks are XBRL garbage.
                for tag in soup.find_all(re.compile(r"^ix:")):
                    tag.unwrap()

                # Remove hidden XBRL context divs (display:none)
                for tag in soup.find_all(True, style=re.compile(r"display\s*:\s*none", re.I)):
                    tag.decompose()

                text = soup.get_text(" ", strip=True)
                # Collapse whitespace
                text = re.sub(r"\s{3,}", "\n\n", text)

                if len(text) < 500:
                    continue

                period = _extract_period(soup, accession)
                cik = TICKER_CIK.get(ticker, "")
                acc_nodash = accession.replace("-", "")
                source_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={filing_type}"

                # Split into ~4000-char chunks to keep context manageable
                chunks = _chunk_text(text, chunk_size=4000, overlap=400)
                for i, chunk in enumerate(chunks):
                    # Tag chunk type: narrative chunks (MD&A, risk factors) vs financial tables
                    chunk_lower = chunk.lower()
                    is_narrative = any(kw in chunk_lower for kw in [
                        "management", "discussion", "analysis", "results of operations",
                        "risk factor", "outlook", "strategy", "competition",
                        "we believe", "the company believes", "attributed to", "driven by",
                        "increased due to", "decreased due to", "compared to prior",
                    ])
                    chunk_type = "narrative" if is_narrative else "financial_table"

                    docs.append(Document(
                        text=chunk,
                        metadata={
                            "ticker": ticker,
                            "filing_type": filing_type,
                            "chunk_type": chunk_type,
                            "period": period,
                            "accession": accession,
                            "chunk_index": i,
                            "source_url": source_url,
                            "source": f"{ticker} {filing_type} ({period}) — chunk {i+1}/{len(chunks)}",
                        }
                    ))
    print(f"Loaded {len(docs)} document chunks from {FILINGS_ROOT}")
    return docs


def _chunk_text(text: str, chunk_size: int = 4000, overlap: int = 400) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks
