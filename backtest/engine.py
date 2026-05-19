"""
Backtest engine — runs any BaseStrategy against historical Alpaca data.

Usage:
  python -m backtest.engine --strategy rotation_13f --start 2023-01-01 --end 2025-01-01
  python -m backtest.engine --strategy quality_momentum --start 2022-01-01
"""

import argparse
from datetime import datetime
import pandas as pd
from rich.console import Console
from rich.table import Table

from data.alpaca_client import get_bars
from strategies.rotation_13f import Rotation13FStrategy
from strategies.quality_momentum import QualityMomentumStrategy
from strategies.etf_basis_arb import ETFBasisArbStrategy
from strategies.macro_vol_frontrun import MacroVolFrontRunStrategy
from .metrics import compute_metrics

console = Console()

STRATEGIES = {
    "rotation_13f": Rotation13FStrategy,
    "quality_momentum": QualityMomentumStrategy,
    "etf_basis_arb": ETFBasisArbStrategy,
    "macro_vol_frontrun": MacroVolFrontRunStrategy,
}


def run_backtest(strategy_name: str, start: str, end: str = None, initial_capital: float = 100_000):
    end_dt = datetime.now() if not end else datetime.strptime(end, "%Y-%m-%d")
    start_dt = datetime.strptime(start, "%Y-%m-%d")

    console.print(f"\n[bold cyan]Backtest: {strategy_name}[/bold cyan]")
    console.print(f"Period: {start} → {end or 'today'} | Capital: ${initial_capital:,.0f}\n")

    StrategyClass = STRATEGIES.get(strategy_name)
    if not StrategyClass:
        console.print(f"[red]Unknown strategy: {strategy_name}[/red]")
        console.print(f"Available: {list(STRATEGIES.keys())}")
        return

    strategy = StrategyClass()
    universe = strategy.config.universe

    console.print(f"Fetching data for: {universe}")
    try:
        price_data = get_bars(universe, start=start_dt, end=end_dt)
    except Exception as e:
        console.print(f"[red]Data fetch failed: {e}[/red]")
        console.print("[yellow]Tip: Check your ALPACA_API_KEY in .env[/yellow]")
        return

    if price_data.empty:
        console.print("[red]No price data returned.[/red]")
        return

    # Pivot to wide format: columns = tickers, index = date
    if isinstance(price_data.index, pd.MultiIndex):
        prices_wide = price_data["close"].unstack(level=0)
    else:
        prices_wide = price_data[["close"]].rename(columns={"close": universe[0]})

    portfolio_value = initial_capital
    cash = initial_capital
    positions: dict[str, dict] = {}
    trade_log = []

    for i in range(1, len(prices_wide)):
        window = prices_wide.iloc[:i+1]
        signals = strategy.generate_signals(window)

        for signal in signals:
            ticker = signal.ticker
            price = prices_wide[ticker].iloc[i] if ticker in prices_wide.columns else None
            if price is None or pd.isna(price):
                continue

            if signal.action == "buy" and ticker not in positions:
                cost = price * signal.quantity
                if cost > cash:
                    signal.quantity = int(cash * 0.95 / price)
                    cost = price * signal.quantity
                if signal.quantity <= 0:
                    continue
                cash -= cost
                positions[ticker] = {"qty": signal.quantity, "entry_price": price, "entry_date": window.index[i]}
                trade_log.append({"date": window.index[i], "action": "BUY", "ticker": ticker,
                                  "qty": signal.quantity, "price": price, "reason": signal.reason})

            elif signal.action == "sell" and ticker in positions:
                pos = positions.pop(ticker)
                proceeds = price * pos["qty"]
                cash += proceeds
                pnl = (price - pos["entry_price"]) * pos["qty"]
                trade_log.append({"date": window.index[i], "action": "SELL", "ticker": ticker,
                                  "qty": pos["qty"], "price": price, "pnl": pnl, "reason": signal.reason})

        # Check stop/take profit on open positions
        for ticker in list(positions.keys()):
            if ticker not in prices_wide.columns:
                continue
            current = prices_wide[ticker].iloc[i]
            pos = positions[ticker]
            if strategy.should_exit(ticker, current, pos["entry_price"]):
                proceeds = current * pos["qty"]
                cash += proceeds
                pnl = (current - pos["entry_price"]) * pos["qty"]
                trade_log.append({"date": window.index[i], "action": "SELL (stop/tp)", "ticker": ticker,
                                  "qty": pos["qty"], "price": current, "pnl": pnl, "reason": "stop/tp triggered"})
                del positions[ticker]

        # Mark-to-market portfolio value
        position_value = sum(
            prices_wide[t].iloc[i] * p["qty"]
            for t, p in positions.items()
            if t in prices_wide.columns and not pd.isna(prices_wide[t].iloc[i])
        )
        portfolio_value = cash + position_value

    trade_df = pd.DataFrame(trade_log)
    metrics = compute_metrics(trade_df, initial_capital, portfolio_value)

    _print_results(metrics, trade_df)
    return metrics, trade_df


def _print_results(metrics: dict, trades: pd.DataFrame):
    table = Table(title="Backtest Results", style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Value")

    for k, v in metrics.items():
        table.add_row(k, str(v))

    console.print(table)

    if not trades.empty:
        console.print(f"\n[bold]Trade Log ({len(trades)} trades):[/bold]")
        console.print(trades[["date", "action", "ticker", "qty", "price", "pnl"]].tail(20).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run strategy backtest")
    parser.add_argument("--strategy", required=True, choices=list(STRATEGIES.keys()))
    parser.add_argument("--start", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--end", help="End date YYYY-MM-DD (default: today)")
    parser.add_argument("--capital", type=float, default=100_000)
    args = parser.parse_args()

    run_backtest(args.strategy, args.start, args.end, args.capital)
