"""
Signal scanner: fuses Alpaca price momentum + Capitol Trades congressional flow.
Scores each ticker and prints a ranked watchlist.

Run: PYTHONPATH=. python scripts/signal_scan.py
"""

import os, json, subprocess, sys
from datetime import datetime, timedelta
from dotenv import load_dotenv
import pandas as pd
import numpy as np

load_dotenv()

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
from alpaca.data.timeframe import TimeFrame

# ── CONFIG ────────────────────────────────────────────────────────────────────

UNIVERSE = {
    # AI energy infrastructure
    "CCJ":  "Uranium miner — long-term nuclear supply",
    "PWR":  "Grid builder — record $48B backlog",
    "OKLO": "Advanced fission — Sam Altman backed",
    "URA":  "Uranium ETF",
    "MYRG": "Electrical contractor — grid upgrades",
    "IESC": "Electrical contractor — data centers",
    "PRIM": "Infrastructure — energy + telecom",
    # Defense
    "LMT":  "Lockheed Martin",
    "RTX":  "Raytheon",
    "NOC":  "Northrop Grumman",
    # AI application layer (Jane Street 13F adds)
    "META": "Meta — AI apps",
    "MSFT": "Microsoft — AI infra",
    "AVGO": "Broadcom — AI networking",
    "ORCL": "Oracle — AI cloud",
    # Congressional signals from Capitol Trades
    "CARR": "Carrier Global — bipartisan congressional buy",
    "MA":   "Mastercard — bipartisan congressional buy",
    "MRVL": "Marvell Tech — AI networking + congressional buy",
    "WFC":  "Wells Fargo — Democrat congressional buy",
    "SPGI": "S&P Global — congressional buy",
}

BENCHMARK = "SPY"
MCP_NODE  = "/Users/amangrover/aman/mcp-capitol-trades/build/src/index.js"

# ── HELPERS ───────────────────────────────────────────────────────────────────

def call_mcp(method: str, params: dict, timeout: int = 45) -> dict:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    result  = subprocess.run(
        ["node", MCP_NODE], input=payload, capture_output=True, text=True, timeout=timeout
    )
    lines = [l for l in result.stdout.splitlines() if l.startswith("{")]
    if not lines:
        return {}
    return json.loads(lines[-1]).get("result", {})


def get_congressional_scores() -> dict[str, dict]:
    """Return {ticker: {buys, sells, net_buys, score}} from Capitol Trades buy momentum."""
    scores = {}
    try:
        res = call_mcp("tools/call", {"name": "get_buy_momentum_assets", "arguments": {"limit": 50}})
        content = res.get("content") or (res.get("result") or {}).get("content") or []
        if not content:
            return scores
        data = json.loads(content[0]["text"])
        for asset in data.get("assets", []):
            raw_ticker = asset.get("ticker", "N/A")
            if raw_ticker == "N/A":
                continue
            ticker = raw_ticker.replace(":US", "")
            scores[ticker] = {
                "congress_buys":     asset["buys"],
                "congress_sells":    asset["sells"],
                "congress_net_buys": asset["netBuys"],
                "congress_score":    asset["buySellRatio"],
            }
    except Exception as e:
        print(f"  [warn] Congressional data failed: {e}")
    return scores


def get_price_data(tickers: list[str]) -> pd.DataFrame:
    """Fetch daily OHLCV for the last 6 months. Returns wide DataFrame (cols=tickers, index=date)."""
    client = StockHistoricalDataClient(os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_SECRET_KEY"))
    start  = datetime.now() - timedelta(days=200)
    req    = StockBarsRequest(symbol_or_symbols=tickers, timeframe=TimeFrame.Day, start=start)
    bars   = client.get_stock_bars(req).df
    if isinstance(bars.index, pd.MultiIndex):
        return bars["close"].unstack(level=0)
    return bars[["close"]]


def compute_momentum(prices: pd.DataFrame) -> pd.DataFrame:
    """Compute 1m, 3m, 6m returns and RSI(14) for each ticker."""
    rows = []
    for ticker in prices.columns:
        p = prices[ticker].dropna()
        if len(p) < 30:
            continue
        ret_1m = (p.iloc[-1] - p.iloc[-21]) / p.iloc[-21] if len(p) >= 21 else np.nan
        ret_3m = (p.iloc[-1] - p.iloc[-63]) / p.iloc[-63] if len(p) >= 63 else np.nan
        ret_6m = (p.iloc[-1] - p.iloc[-126]) / p.iloc[-126] if len(p) >= 126 else np.nan

        # RSI(14)
        delta   = p.diff().dropna()
        gain    = delta.clip(lower=0).rolling(14).mean()
        loss    = (-delta.clip(upper=0)).rolling(14).mean()
        rs      = gain / loss.replace(0, np.nan)
        rsi     = (100 - 100 / (1 + rs)).iloc[-1]

        rows.append({
            "ticker": ticker,
            "price":  round(p.iloc[-1], 2),
            "ret_1m": ret_1m,
            "ret_3m": ret_3m,
            "ret_6m": ret_6m,
            "rsi14":  round(rsi, 1),
        })
    return pd.DataFrame(rows).set_index("ticker")


def score_signals(momentum: pd.DataFrame, congress: dict[str, dict]) -> pd.DataFrame:
    """
    Composite score (0–100):
      - 3m momentum rank (40 pts)
      - 6m momentum rank (30 pts)
      - Congressional net-buy score (30 pts)
    """
    df = momentum.copy()

    # Add congressional data
    df["congress_buys"]     = df.index.map(lambda t: congress.get(t, {}).get("congress_buys", 0))
    df["congress_net_buys"] = df.index.map(lambda t: congress.get(t, {}).get("congress_net_buys", 0))
    df["congress_score"]    = df.index.map(lambda t: congress.get(t, {}).get("congress_score", 0))

    n = len(df)
    df["mom_3m_rank"] = df["ret_3m"].rank(pct=True, na_option="bottom") * 40
    df["mom_6m_rank"] = df["ret_6m"].rank(pct=True, na_option="bottom") * 30
    df["cong_rank"]   = df["congress_score"].rank(pct=True, na_option="bottom") * 30

    df["composite"] = (df["mom_3m_rank"] + df["mom_6m_rank"] + df["cong_rank"]).round(1)
    return df.sort_values("composite", ascending=False)


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    tickers = list(UNIVERSE.keys()) + [BENCHMARK]
    print(f"\n{'='*65}")
    print(f"  TRADING-LAB SIGNAL SCAN  —  {datetime.now():%Y-%m-%d %H:%M}")
    print(f"{'='*65}\n")

    print("▶ Fetching price data from Alpaca...")
    prices = get_price_data(tickers)

    print("▶ Fetching congressional signals from Capitol Trades MCP...")
    congress = get_congressional_scores()
    print(f"  Found {len(congress)} tickers with congressional activity\n")

    spy_6m = (prices[BENCHMARK].iloc[-1] - prices[BENCHMARK].iloc[-126]) / prices[BENCHMARK].iloc[-126]
    print(f"  SPY benchmark 6m return: {spy_6m:.1%}\n")

    momentum = compute_momentum(prices.drop(columns=[BENCHMARK], errors="ignore"))
    scored   = score_signals(momentum, congress)

    # ── Print ranked table ────────────────────────────────────────────────────
    print(f"{'Ticker':<6} {'Price':>7} {'1M':>7} {'3M':>7} {'6M':>7} {'RSI':>5} {'Cong':>5} {'Score':>6}  Theme")
    print("-" * 90)
    for ticker, row in scored.iterrows():
        theme = UNIVERSE.get(ticker, "")[:40]
        cong  = f"+{int(row['congress_net_buys'])}" if row["congress_net_buys"] > 0 else str(int(row["congress_net_buys"]))
        print(
            f"{ticker:<6} "
            f"${row['price']:>7.2f} "
            f"{row['ret_1m']:>+6.1%} "
            f"{row['ret_3m']:>+6.1%} "
            f"{row['ret_6m']:>+6.1%} "
            f"{row['rsi14']:>5.0f} "
            f"{cong:>5} "
            f"{row['composite']:>6.0f}  "
            f"{theme}"
        )

    # ── Top picks ─────────────────────────────────────────────────────────────
    top = scored[scored["composite"] >= 60].index.tolist()
    print(f"\n{'='*65}")
    print(f"  TOP PICKS (composite score ≥ 60):  {', '.join(top) or 'None'}")
    print(f"{'='*65}")

    # ── Flag signals ──────────────────────────────────────────────────────────
    print("\n⚡ SIGNALS:")
    for ticker, row in scored.head(8).iterrows():
        flags = []
        if row.get("ret_3m", 0) > 0.20:  flags.append("strong 3m momentum")
        if row.get("congress_net_buys", 0) >= 2: flags.append(f"congress +{int(row['congress_net_buys'])} net buys")
        if 40 < row.get("rsi14", 50) < 60: flags.append("RSI neutral — not overbought")
        if row.get("rsi14", 50) > 70:      flags.append("⚠ RSI overbought")
        if flags:
            print(f"  {ticker}: {' | '.join(flags)}")

    print()


if __name__ == "__main__":
    main()
