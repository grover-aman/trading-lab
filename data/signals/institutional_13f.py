"""
Institutional 13F signal fetcher.
Tracks quarterly hedge fund position changes (Jane Street, top quant funds).
45-day filing lag built in — we enter positions after the lag to confirm signal.

Sources:
  - SEC EDGAR: https://www.sec.gov/cgi-bin/browse-edgar
  - WisdomWhale: https://whalewisdom.com/filer/jane-street-group-llc (free)
  - HedgeFollow: https://hedgefollow.com/funds/Jane+Street+Group (free)
"""

import requests
import pandas as pd
from datetime import datetime


JANE_STREET_CIK = "0001595888"

TRACKED_FUNDS = {
    "jane_street": "0001595888",
    "millennium": "0001273931",
    "citadel": "0001423053",
    "two_sigma": "0001462418",
}

# Q4 2025 Jane Street 13F — manually seeded from research
# Update quarterly from: https://whalewisdom.com/filer/jane-street-group-llc
JANE_STREET_Q4_2025 = {
    "added": {
        "QQQ": 10_000_000_000,
        "META": 6_800_000_000,
        "NFLX": 3_300_000_000,
        "MSFT": 2_700_000_000,
        "SLV": 2_400_000_000,
        "GLD": 2_200_000_000,
        "AMZN": 1_900_000_000,
        "AVGO": 1_800_000_000,
        "ORCL": 1_700_000_000,
        "TLT": 1_600_000_000,
    },
    "reduced": {
        "NVDA": -9_800_000_000,
        "IWM": -7_100_000_000,
        "TSLA": -6_700_000_000,
        "SPY": -4_700_000_000,
        "AMD": -2_000_000_000,
        "AAPL": -1_800_000_000,
        "MU": -1_700_000_000,
        "PDD": -1_600_000_000,
        "PANW": -1_400_000_000,
        "TSM": -1_200_000_000,
    },
    "filing_date": "2026-02-14",
    "period": "2025-12-31",
}


def get_top_additions(quarter_data: dict, top_n: int = 5) -> list[str]:
    """Return top N tickers by dollar value added."""
    added = quarter_data.get("added", {})
    sorted_tickers = sorted(added.items(), key=lambda x: x[1], reverse=True)
    return [ticker for ticker, _ in sorted_tickers[:top_n]]


def get_rotation_signal(quarter_data: dict) -> dict:
    """
    Build a rotation signal: long top additions, short top reductions.
    Entry: filing_date + 45 days (lag for signal confirmation).
    """
    filing_date = datetime.strptime(quarter_data["filing_date"], "%Y-%m-%d")
    entry_date = filing_date + pd.Timedelta(days=45)
    return {
        "long": get_top_additions(quarter_data, top_n=5),
        "avoid": list(quarter_data.get("reduced", {}).keys())[:5],
        "entry_after": entry_date.strftime("%Y-%m-%d"),
        "hold_days": 90,
    }


def fetch_sec_13f(cik: str, period: str = None) -> pd.DataFrame:
    """
    Fetch 13F holdings from SEC EDGAR for a given fund CIK.
    period format: YYYYMMDD (e.g. '20251231')
    """
    url = f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"
    headers = {"User-Agent": "trading-lab research@tradeaiedge.com"}
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        filings = data.get("filings", {}).get("recent", {})
        df = pd.DataFrame(filings)
        mask = df["form"] == "13F-HR"
        return df[mask][["accessionNumber", "filingDate", "reportDate"]].reset_index(drop=True)
    except Exception as e:
        print(f"SEC EDGAR fetch failed for CIK {cik}: {e}")
        return pd.DataFrame()


if __name__ == "__main__":
    signal = get_rotation_signal(JANE_STREET_Q4_2025)
    print("Jane Street Q4 2025 Rotation Signal:")
    print(f"  LONG:  {signal['long']}")
    print(f"  AVOID: {signal['avoid']}")
    print(f"  Entry after: {signal['entry_after']}")
    print(f"  Hold: {signal['hold_days']} days")

    print("\nFetching Jane Street SEC filings...")
    filings = fetch_sec_13f(JANE_STREET_CIK)
    print(filings.head(10).to_string())
