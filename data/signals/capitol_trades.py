"""
Congressional trading signal fetcher.
Source: https://www.capitoltrades.com/ (free, no API key needed for basic scraping)
Disclosures have a 30-45 day lag by law — factor into strategy entry timing.
"""

import requests
import pandas as pd
from datetime import datetime, timedelta


CAPITOL_TRADES_URL = "https://www.capitoltrades.com/trades"

ENERGY_SECTORS = ["Energy", "Utilities", "Industrials"]
TARGET_TICKERS = ["CCJ", "PWR", "OKLO", "SMR", "URA", "MYRG", "IESC", "PRIM", "XLU", "XLE"]


def fetch_recent_trades(days_back: int = 60) -> pd.DataFrame:
    """
    Fetch recent congressional trades from Capitol Trades.
    Returns DataFrame with columns: politician, ticker, transaction_type, amount, date_disclosed.
    """
    # Capitol Trades has a public API endpoint — check their docs for current rate limits
    url = "https://www.capitoltrades.com/api/trades"
    params = {
        "pageSize": 100,
        "sortBy": "disclosedAt",
        "sortOrder": "desc",
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        trades = pd.DataFrame(data.get("data", []))
        if trades.empty:
            return trades
        trades["disclosedAt"] = pd.to_datetime(trades["disclosedAt"])
        cutoff = datetime.now() - timedelta(days=days_back)
        return trades[trades["disclosedAt"] >= cutoff].reset_index(drop=True)
    except Exception as e:
        print(f"Capitol Trades fetch failed: {e}")
        return pd.DataFrame()


def filter_energy_nuclear(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return trades
    mask = trades["ticker"].isin(TARGET_TICKERS)
    return trades[mask].reset_index(drop=True)


def get_buy_signal_tickers(days_back: int = 60) -> list[str]:
    """Return tickers where congress members are NET buyers in target universe."""
    trades = fetch_recent_trades(days_back)
    filtered = filter_energy_nuclear(trades)
    if filtered.empty:
        return []
    buys = filtered[filtered["transactionType"].str.lower().str.contains("purchase", na=False)]
    sells = filtered[filtered["transactionType"].str.lower().str.contains("sale", na=False)]
    buy_tickers = set(buys["ticker"].unique())
    sell_tickers = set(sells["ticker"].unique())
    return list(buy_tickers - sell_tickers)


if __name__ == "__main__":
    print("Fetching recent congressional trades...")
    trades = fetch_recent_trades(60)
    filtered = filter_energy_nuclear(trades)
    print(f"Found {len(filtered)} trades in target tickers")
    print(filtered[["ticker", "politician", "transactionType", "amount", "disclosedAt"]].to_string())
    print("\nNet buy signal tickers:", get_buy_signal_tickers())
