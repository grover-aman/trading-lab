"""
Quick backtest runner — tests quality_momentum strategy against Alpaca historical data.

Run: PYTHONPATH=. python scripts/backtest_run.py
"""

import os, sys
from datetime import datetime, timedelta
from dotenv import load_dotenv
import pandas as pd
import numpy as np

load_dotenv()

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

UNIVERSE  = ["CCJ", "PWR", "OKLO", "URA", "META", "MSFT", "AVGO", "ORCL", "MRVL", "CARR"]
BENCHMARK = "SPY"
START     = datetime(2024, 5, 1)
END       = datetime(2026, 5, 16)
CAPITAL   = 100_000.0
REBAL_DAYS = 30     # rebalance monthly
TOP_N      = 5      # hold top-N momentum names
STOP_LOSS  = -0.10
TAKE_PROFIT = 0.30


def fetch_prices(tickers):
    client = StockHistoricalDataClient(os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_SECRET_KEY"))
    req    = StockBarsRequest(symbol_or_symbols=tickers + [BENCHMARK], timeframe=TimeFrame.Day, start=START, end=END)
    bars   = client.get_stock_bars(req).df
    return bars["close"].unstack(level=0)


def momentum_score(prices: pd.Series, lookback=63) -> float:
    if len(prices) < lookback:
        return -999
    return (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback]


def run():
    print(f"\n{'='*60}")
    print(f"  BACKTEST: Quality Momentum + AI Energy Infra")
    print(f"  Period: {START:%Y-%m-%d} → {END:%Y-%m-%d}")
    print(f"  Universe: {UNIVERSE}")
    print(f"  Capital: ${CAPITAL:,.0f}  |  Top-{TOP_N} momentum  |  Rebal {REBAL_DAYS}d")
    print(f"{'='*60}\n")

    prices = fetch_prices(UNIVERSE)
    print(f"Data: {len(prices)} trading days, {len(prices.columns)} tickers\n")

    spy    = prices[BENCHMARK]
    stocks = prices.drop(columns=[BENCHMARK])

    cash       = CAPITAL
    holdings: dict[str, float] = {}   # ticker -> shares
    entry_px:  dict[str, float] = {}
    trade_log  = []
    portfolio_ts = []
    last_rebal = None

    for i in range(63, len(stocks)):
        date    = stocks.index[i]
        window  = stocks.iloc[:i+1]
        cur_px  = stocks.iloc[i]

        # Portfolio value
        pos_val = sum(cur_px.get(t, 0) * q for t, q in holdings.items())
        port_val = cash + pos_val
        portfolio_ts.append({"date": date, "value": port_val})

        # Stop-loss / take-profit check
        for t in list(holdings.keys()):
            if t not in cur_px or pd.isna(cur_px[t]):
                continue
            pnl = (cur_px[t] - entry_px[t]) / entry_px[t]
            if pnl <= STOP_LOSS or pnl >= TAKE_PROFIT:
                proceeds = cur_px[t] * holdings[t]
                cash += proceeds
                trade_log.append({"date": date, "action": "SELL", "ticker": t,
                                   "price": cur_px[t], "shares": holdings[t],
                                   "pnl_pct": pnl, "reason": "stop/tp"})
                del holdings[t], entry_px[t]

        # Monthly rebalance
        if last_rebal is None or (date - last_rebal).days >= REBAL_DAYS:
            scores = {t: momentum_score(window[t]) for t in window.columns}
            top    = sorted(scores, key=scores.get, reverse=True)[:TOP_N]
            top    = [t for t in top if scores[t] > 0]  # only positive momentum

            # Exit positions not in new top
            for t in list(holdings.keys()):
                if t not in top:
                    proceeds = cur_px.get(t, entry_px[t]) * holdings[t]
                    cash += proceeds
                    pnl = (cur_px.get(t, entry_px[t]) - entry_px[t]) / entry_px[t]
                    trade_log.append({"date": date, "action": "SELL", "ticker": t,
                                       "price": cur_px.get(t), "shares": holdings[t],
                                       "pnl_pct": pnl, "reason": "rebalance"})
                    del holdings[t], entry_px[t]

            # Enter new positions — equal weight among top picks
            new_entries = [t for t in top if t not in holdings]
            if new_entries and cash > 1000:
                alloc = (cash * 0.95) / len(new_entries)
                for t in new_entries:
                    if pd.isna(cur_px.get(t)):
                        continue
                    shares = alloc / cur_px[t]
                    cost   = shares * cur_px[t]
                    cash  -= cost
                    holdings[t] = shares
                    entry_px[t] = cur_px[t]
                    trade_log.append({"date": date, "action": "BUY", "ticker": t,
                                       "price": cur_px[t], "shares": shares,
                                       "reason": f"momentum {scores[t]:.1%}"})

            last_rebal = date

    # Final liquidation
    final_date = stocks.index[-1]
    final_px   = stocks.iloc[-1]
    for t, shares in holdings.items():
        proceeds = final_px.get(t, entry_px[t]) * shares
        cash += proceeds
        pnl = (final_px.get(t, entry_px[t]) - entry_px[t]) / entry_px[t]
        trade_log.append({"date": final_date, "action": "SELL (final)", "ticker": t,
                           "price": final_px.get(t), "shares": shares,
                           "pnl_pct": pnl, "reason": "end of backtest"})

    # ── Results ──────────────────────────────────────────────────────────────
    port_df = pd.DataFrame(portfolio_ts).set_index("date")
    total_ret  = (cash - CAPITAL) / CAPITAL
    spy_ret    = (spy.iloc[-1] - spy.iloc[63]) / spy.iloc[63]
    alpha      = total_ret - spy_ret

    port_df["daily_ret"] = port_df["value"].pct_change()
    sharpe = (port_df["daily_ret"].mean() / port_df["daily_ret"].std()) * np.sqrt(252)

    rolling_max = port_df["value"].cummax()
    drawdown    = (port_df["value"] - rolling_max) / rolling_max
    max_dd      = drawdown.min()

    trades  = pd.DataFrame(trade_log)
    sells   = trades[trades["action"].str.startswith("SELL")].copy()
    sells["pnl_pct"] = pd.to_numeric(sells["pnl_pct"], errors="coerce")
    wins    = sells[sells["pnl_pct"] > 0]
    win_rate = len(wins) / len(sells) if len(sells) > 0 else 0

    print(f"{'─'*45}")
    print(f"  Final Portfolio:  ${cash:>12,.2f}")
    print(f"  Total Return:     {total_ret:>+10.1%}")
    print(f"  SPY Return:       {spy_ret:>+10.1%}")
    print(f"  Alpha vs SPY:     {alpha:>+10.1%}")
    print(f"  Sharpe Ratio:     {sharpe:>10.2f}")
    print(f"  Max Drawdown:     {max_dd:>10.1%}")
    print(f"  Total Trades:     {len(trades):>10}")
    print(f"  Win Rate:         {win_rate:>10.1%}")
    print(f"{'─'*45}\n")

    print("Top 10 trades by P&L:")
    if not sells.empty and "pnl_pct" in sells:
        top_trades = sells.dropna(subset=["pnl_pct"]).sort_values("pnl_pct", ascending=False).head(10)
        for _, r in top_trades.iterrows():
            print(f"  {str(r['date'])[:10]}  {r['ticker']:<6}  {r['action']:<12}  {r['pnl_pct']:>+6.1%}  ({r['reason']})")

    print(f"\n{'='*60}\n")
    return {"total_return": total_ret, "alpha": alpha, "sharpe": sharpe, "max_drawdown": max_dd}


if __name__ == "__main__":
    run()
