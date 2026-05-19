"""
Options flow signal module.
Tracks unusual options activity as a directional signal.

Free sources:
  - Barchart unusual activity: https://www.barchart.com/options/unusual-activity
  - Market Chameleon: https://marketchameleon.com/Reports/UnusualOptionVolumeReport
  - CBOE data: https://www.cboe.com/us/options/market_statistics/

Paid / richer:
  - Unusual Whales: https://unusualwhales.com
  - FlowAlgo, SpotGamma
"""

import requests
import pandas as pd
from datetime import datetime


TARGET_TICKERS = ["CCJ", "PWR", "OKLO", "SMR", "URA", "MYRG", "IESC", "XLU", "XLE", "XLK"]


def fetch_barchart_unusual(ticker: str = None) -> pd.DataFrame:
    """
    Fetch unusual options activity from Barchart public endpoint.
    Returns top unusual option contracts by volume/OI ratio.
    Note: Barchart rate-limits scraping — use sparingly or get API key.
    """
    url = "https://www.barchart.com/proxies/core-api/v1/options/unusual-activity"
    params = {
        "fields": "symbol,expirationType,strikePrice,optionType,volume,openInterest,volumeOpenInterestRatio,impliedVolatility",
        "orderBy": "volumeOpenInterestRatio",
        "orderDir": "desc",
        "limit": 100,
    }
    if ticker:
        params["symbol"] = ticker
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://www.barchart.com/options/unusual-activity",
    }
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return pd.DataFrame(data.get("data", []))
    except Exception as e:
        print(f"Barchart fetch failed: {e}")
        return pd.DataFrame()


def score_flow(df: pd.DataFrame) -> pd.DataFrame:
    """
    Score option flow entries.
    High score = large call volume relative to OI, high IV = directional bullish bet.
    """
    if df.empty:
        return df
    df = df.copy()
    df["bullish"] = df["optionType"].str.lower() == "call"
    df["vol_oi_ratio"] = pd.to_numeric(df.get("volumeOpenInterestRatio", 0), errors="coerce")
    df["score"] = df["vol_oi_ratio"] * df["bullish"].astype(int)
    return df.sort_values("score", ascending=False)


def get_bullish_tickers(min_vol_oi_ratio: float = 5.0) -> list[str]:
    """Return tickers with strong bullish call flow in our target universe."""
    results = []
    for ticker in TARGET_TICKERS:
        df = fetch_barchart_unusual(ticker)
        if df.empty:
            continue
        scored = score_flow(df)
        bullish_flow = scored[
            (scored["bullish"]) & (scored["vol_oi_ratio"] >= min_vol_oi_ratio)
        ]
        if not bullish_flow.empty:
            results.append(ticker)
    return results


if __name__ == "__main__":
    print("Scanning unusual options flow in target tickers...")
    bullish = get_bullish_tickers(min_vol_oi_ratio=3.0)
    print(f"Bullish flow detected in: {bullish}")
