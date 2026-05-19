"""
Backtest: Quality Momentum + AI Energy Infra
Tuned v2: VIX regime filter, vol-adjusted sizing, drawdown circuit breaker, trend filter.

Run: PYTHONPATH=. python scripts/backtest_run.py
"""

import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
import pandas as pd
import numpy as np
import yfinance as yf

load_dotenv()

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

# ── CONFIG ────────────────────────────────────────────────────────────────────

UNIVERSE    = ["CCJ", "PWR", "OKLO", "URA", "META", "MSFT", "AVGO", "ORCL", "MRVL", "CARR"]
BENCHMARK   = "SPY"
START       = datetime(2024, 5, 1)
END         = datetime(2026, 5, 16)
CAPITAL     = 100_000.0
REBAL_DAYS  = 30
TOP_N       = 5

# Risk controls
STOP_LOSS       = -0.10    # per-trade stop loss
TAKE_PROFIT     = 0.30
MAX_PORT_DD     = -0.18    # circuit breaker: go to cash if portfolio drops >18% from peak
RECOVERY_DD     = -0.10    # re-enter when drawdown recovers to -10%
MAX_VOL_WEIGHT  = 0.25     # max single position % (vol-adjusted)
MIN_VOL_WEIGHT  = 0.05     # min single position %

# VIX regime thresholds (loosened — less hair-trigger on reducing allocation)
VIX_FULL        = 22       # < 22: full allocation
VIX_HALF        = 32       # 22-32: 75% allocation
VIX_CASH        = 42       # > 42: no new entries (true panic only)


# ── DATA FETCH ────────────────────────────────────────────────────────────────

def fetch_prices(tickers: list[str]) -> pd.DataFrame:
    client = StockHistoricalDataClient(os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_SECRET_KEY"))
    req    = StockBarsRequest(symbol_or_symbols=tickers + [BENCHMARK],
                              timeframe=TimeFrame.Day, start=START, end=END)
    bars   = client.get_stock_bars(req).df
    return bars["close"].unstack(level=0)


def fetch_vix() -> pd.Series:
    raw = yf.download("^VIX", start=START - timedelta(days=30), end=END, progress=False)["Close"]
    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    return raw.squeeze()


# ── SIGNAL HELPERS ────────────────────────────────────────────────────────────

def momentum_score(prices: pd.Series, lookback: int = 63) -> float:
    if len(prices) < lookback:
        return -999.0
    return float((prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback])


def realized_vol(prices: pd.Series, window: int = 20) -> float:
    """Annualized 20-day realized volatility."""
    if len(prices) < window + 1:
        return 0.30
    rets = prices.pct_change().dropna().iloc[-window:]
    return float(rets.std() * np.sqrt(252))


def above_ma(prices: pd.Series, window: int = 50) -> bool:
    """True if current price is above its N-day moving average (uptrend filter)."""
    if len(prices) < window:
        return True
    return float(prices.iloc[-1]) > float(prices.iloc[-window:].mean())


def vix_alloc_factor(vix_val: float) -> float:
    """Scale allocation by VIX regime."""
    if vix_val < VIX_FULL:
        return 1.0
    elif vix_val < VIX_HALF:
        return 0.75         # modest reduction in uncertain markets
    elif vix_val < VIX_CASH:
        return 0.40         # significant reduction in fearful markets
    else:
        return 0.0          # extreme fear only → no new entries


def vol_position_size(ticker_vol: float, cash: float, n_positions: int) -> float:
    """
    Inverse-volatility position sizing.
    Lower vol ticker → larger allocation, higher vol → smaller.
    Clamps between MIN and MAX_VOL_WEIGHT of portfolio.
    """
    base_alloc = 1.0 / max(ticker_vol, 0.10)    # raw inverse-vol weight
    normalised = base_alloc / (1.0 / 0.20)       # normalise around 20% vol baseline
    weight     = np.clip(normalised / n_positions, MIN_VOL_WEIGHT, MAX_VOL_WEIGHT)
    return cash * weight


# ── BACKTEST ENGINE ───────────────────────────────────────────────────────────

def run():
    print(f"\n{'='*65}")
    print(f"  BACKTEST v2: Momentum + VIX Filter + Vol Sizing + DD Breaker")
    print(f"  Period : {START:%Y-%m-%d} → {END:%Y-%m-%d}")
    print(f"  Universe: {UNIVERSE}")
    print(f"  Capital : ${CAPITAL:,.0f}  |  Top-{TOP_N}  |  Rebal {REBAL_DAYS}d")
    print(f"  Stops   : SL={STOP_LOSS:.0%}  TP={TAKE_PROFIT:.0%}  MaxDD={MAX_PORT_DD:.0%}")
    print(f"  VIX     : full<{VIX_FULL}  60%<{VIX_HALF}  30%<{VIX_CASH}  cash>{VIX_CASH}")
    print(f"{'='*65}\n")

    print("▶ Fetching price data (Alpaca)...")
    prices = fetch_prices(UNIVERSE)
    print("▶ Fetching VIX data (Yahoo Finance)...")
    vix_series = fetch_vix()

    spy    = prices[BENCHMARK]
    stocks = prices.drop(columns=[BENCHMARK])

    # Align VIX to trading days — strip tz from both sides before reindex
    stocks.index = stocks.index.tz_localize(None) if stocks.index.tz is not None else stocks.index
    vix_aligned  = vix_series.reindex(stocks.index, method="ffill")

    cash          = CAPITAL
    holdings:     dict[str, float] = {}   # ticker → shares
    entry_px:     dict[str, float] = {}
    port_peak     = CAPITAL
    circuit_open  = False                 # True = circuit breaker tripped, in cash
    trade_log     = []
    portfolio_ts  = []
    last_rebal    = None

    print(f"Data: {len(stocks)} trading days, {len(stocks.columns)} tickers\n")

    for i in range(63, len(stocks)):
        date   = stocks.index[i]
        window = stocks.iloc[:i+1]
        cur_px = stocks.iloc[i]
        vix    = float(vix_aligned.iloc[i]) if not pd.isna(vix_aligned.iloc[i]) else 20.0

        # ── Portfolio value ──────────────────────────────────────────────────
        pos_val  = sum(float(cur_px.get(t, entry_px[t])) * q for t, q in holdings.items())
        port_val = cash + pos_val
        port_peak = max(port_peak, port_val)
        port_dd   = (port_val - port_peak) / port_peak
        portfolio_ts.append({"date": date, "value": port_val, "vix": vix, "drawdown": port_dd})

        # ── Circuit breaker ──────────────────────────────────────────────────
        if port_dd <= MAX_PORT_DD and not circuit_open:
            circuit_open = True
            print(f"  ⚡ Circuit breaker OPEN at {date:%Y-%m-%d}  DD={port_dd:.1%}  VIX={vix:.1f}")
            # Liquidate everything
            for t in list(holdings.keys()):
                p = float(cur_px.get(t, entry_px[t]))
                cash += p * holdings[t]
                pnl  = (p - entry_px[t]) / entry_px[t]
                trade_log.append({"date": date, "action": "SELL (circuit)", "ticker": t,
                                   "price": p, "shares": holdings[t], "pnl_pct": pnl,
                                   "reason": f"circuit breaker DD={port_dd:.1%}"})
            holdings.clear(); entry_px.clear()

        if circuit_open and port_dd >= RECOVERY_DD:
            circuit_open = False
            print(f"  ✅ Circuit breaker CLOSED at {date:%Y-%m-%d}  DD={port_dd:.1%}")

        if circuit_open:
            continue

        # ── Stop-loss / take-profit ──────────────────────────────────────────
        for t in list(holdings.keys()):
            if t not in cur_px or pd.isna(cur_px[t]):
                continue
            p   = float(cur_px[t])
            pnl = (p - entry_px[t]) / entry_px[t]
            if pnl <= STOP_LOSS or pnl >= TAKE_PROFIT:
                cash += p * holdings[t]
                trade_log.append({"date": date, "action": "SELL", "ticker": t,
                                   "price": p, "shares": holdings[t], "pnl_pct": pnl,
                                   "reason": "stop-loss" if pnl <= STOP_LOSS else "take-profit"})
                del holdings[t], entry_px[t]

        # ── Monthly rebalance ────────────────────────────────────────────────
        if last_rebal is None or (date - last_rebal).days >= REBAL_DAYS:
            alloc_factor = vix_alloc_factor(vix)

            scores = {}
            for t in window.columns:
                if pd.isna(cur_px.get(t)):
                    continue
                mom = momentum_score(window[t])
                if mom > 0 and above_ma(window[t]):   # uptrend filter
                    scores[t] = mom

            top = sorted(scores, key=scores.get, reverse=True)[:TOP_N]

            # Exit positions not in new top
            for t in list(holdings.keys()):
                if t not in top:
                    p   = float(cur_px.get(t, entry_px[t]))
                    pnl = (p - entry_px[t]) / entry_px[t]
                    cash += p * holdings[t]
                    trade_log.append({"date": date, "action": "SELL", "ticker": t,
                                       "price": p, "shares": holdings[t], "pnl_pct": pnl,
                                       "reason": "rebalance"})
                    del holdings[t], entry_px[t]

            # Enter new positions — vol-adjusted sizing, VIX-scaled
            new_entries = [t for t in top if t not in holdings]
            if new_entries and cash > 500 and alloc_factor > 0:
                deployable = cash * alloc_factor
                for t in new_entries:
                    if pd.isna(cur_px.get(t)):
                        continue
                    tv   = realized_vol(window[t])
                    alloc = vol_position_size(tv, deployable, len(new_entries))
                    shares = alloc / float(cur_px[t])
                    cost   = shares * float(cur_px[t])
                    if cost > cash:
                        continue
                    cash -= cost
                    holdings[t] = shares
                    entry_px[t] = float(cur_px[t])
                    trade_log.append({"date": date, "action": "BUY", "ticker": t,
                                       "price": float(cur_px[t]), "shares": shares,
                                       "reason": f"mom={scores[t]:.1%} vol={tv:.0%} vix={vix:.0f} alloc={alloc_factor:.0%}"})

            last_rebal = date

    # ── Final liquidation ────────────────────────────────────────────────────
    final_px = stocks.iloc[-1]
    for t, q in holdings.items():
        p    = float(final_px.get(t, entry_px[t]))
        pnl  = (p - entry_px[t]) / entry_px[t]
        cash += p * q
        trade_log.append({"date": END, "action": "SELL (final)", "ticker": t,
                           "price": p, "shares": q, "pnl_pct": pnl, "reason": "end"})

    # ── Metrics ──────────────────────────────────────────────────────────────
    port_df    = pd.DataFrame(portfolio_ts).set_index("date")
    total_ret  = (cash - CAPITAL) / CAPITAL
    spy_start  = float(spy.iloc[63])
    spy_end    = float(spy.iloc[-1])
    spy_ret    = (spy_end - spy_start) / spy_start
    alpha      = total_ret - spy_ret

    daily_ret  = port_df["value"].pct_change().dropna()
    sharpe     = float(daily_ret.mean() / daily_ret.std() * np.sqrt(252))

    rolling_max = port_df["value"].cummax()
    drawdown    = (port_df["value"] - rolling_max) / rolling_max
    max_dd      = float(drawdown.min())

    # Calmar ratio
    calmar = total_ret / abs(max_dd) if max_dd != 0 else 0

    trades = pd.DataFrame(trade_log)
    sells  = trades[trades["action"].str.startswith("SELL")].copy()
    sells["pnl_pct"] = pd.to_numeric(sells.get("pnl_pct", pd.Series()), errors="coerce")
    wins   = sells[sells["pnl_pct"] > 0]
    win_rate = len(wins) / len(sells) if len(sells) else 0

    # avg win / avg loss
    avg_win  = wins["pnl_pct"].mean() if len(wins) else 0
    avg_loss = sells[sells["pnl_pct"] <= 0]["pnl_pct"].mean() if len(sells[sells["pnl_pct"] <= 0]) else 0
    profit_factor = (wins["pnl_pct"].sum() / abs(sells[sells["pnl_pct"] <= 0]["pnl_pct"].sum())
                     if sells[sells["pnl_pct"] <= 0]["pnl_pct"].sum() != 0 else float("inf"))

    print(f"{'─'*50}")
    print(f"  Final Portfolio :  ${cash:>13,.2f}")
    print(f"  Total Return    :  {total_ret:>+12.1%}")
    print(f"  SPY Return      :  {spy_ret:>+12.1%}")
    print(f"  Alpha vs SPY    :  {alpha:>+12.1%}")
    print(f"  Sharpe Ratio    :  {sharpe:>12.2f}")
    print(f"  Max Drawdown    :  {max_dd:>12.1%}   (was -31.5% before)")
    print(f"  Calmar Ratio    :  {calmar:>12.2f}   (return/max-DD)")
    print(f"  Total Trades    :  {len(trades):>12}")
    print(f"  Win Rate        :  {win_rate:>12.1%}")
    print(f"  Avg Win         :  {avg_win:>+12.1%}")
    print(f"  Avg Loss        :  {avg_loss:>+12.1%}")
    print(f"  Profit Factor   :  {profit_factor:>12.2f}")
    print(f"{'─'*50}\n")

    print("Top 10 winning trades:")
    if not sells.empty:
        top_t = sells.dropna(subset=["pnl_pct"]).sort_values("pnl_pct", ascending=False).head(10)
        for _, r in top_t.iterrows():
            print(f"  {str(r['date'])[:10]}  {r['ticker']:<6}  {r['pnl_pct']:>+6.1%}  {r['reason']}")

    print(f"\nVIX regime distribution:")
    print(f"  Full alloc (VIX<{VIX_FULL})  : {(port_df['vix']<VIX_FULL).mean():.0%} of days")
    print(f"  60%  alloc (VIX<{VIX_HALF})  : {((port_df['vix']>=VIX_FULL)&(port_df['vix']<VIX_HALF)).mean():.0%} of days")
    print(f"  30%  alloc (VIX<{VIX_CASH})  : {((port_df['vix']>=VIX_HALF)&(port_df['vix']<VIX_CASH)).mean():.0%} of days")
    print(f"  Cash only  (VIX>{VIX_CASH})  : {(port_df['vix']>=VIX_CASH).mean():.0%} of days")
    print(f"\n{'='*65}\n")

    return {"total_return": total_ret, "alpha": alpha, "sharpe": sharpe, "max_drawdown": max_dd, "calmar": calmar}


if __name__ == "__main__":
    run()
