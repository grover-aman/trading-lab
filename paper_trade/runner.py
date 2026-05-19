"""
Live paper trading runner.
Runs a strategy on a schedule, executes via Alpaca paper trading API.

Usage:
  python -m paper_trade.runner --strategy quality_momentum
  python -m paper_trade.runner --strategy rotation_13f --dry-run
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
import schedule
from rich.console import Console

from data.alpaca_client import get_account, get_bars, place_market_order, get_positions
from strategies.rotation_13f import Rotation13FStrategy
from strategies.quality_momentum import QualityMomentumStrategy
from strategies.macro_vol_frontrun import MacroVolFrontRunStrategy

console = Console()
LOGS_DIR = Path(__file__).parent.parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)

STRATEGIES = {
    "rotation_13f": Rotation13FStrategy,
    "quality_momentum": QualityMomentumStrategy,
    "macro_vol_frontrun": MacroVolFrontRunStrategy,
}


def log_trade(trade: dict):
    log_file = LOGS_DIR / "trades.jsonl"
    with open(log_file, "a") as f:
        f.write(json.dumps({**trade, "logged_at": datetime.now().isoformat()}) + "\n")


def run_strategy_cycle(strategy, dry_run: bool = False):
    console.rule(f"[cyan]{strategy.name}[/cyan] — {datetime.now():%Y-%m-%d %H:%M}")

    account = get_account()
    portfolio_value = float(account.portfolio_value)
    console.print(f"Portfolio: ${portfolio_value:,.2f} | Cash: ${float(account.cash):,.2f}")

    from datetime import timedelta
    bars = get_bars(strategy.config.universe, start=datetime.now() - timedelta(days=365))
    if bars.empty:
        console.print("[yellow]No market data — skipping cycle[/yellow]")
        return

    if isinstance(bars.index, __import__("pandas").MultiIndex):
        prices = bars["close"].unstack(level=0)
    else:
        prices = bars[["close"]].rename(columns={"close": strategy.config.universe[0]})

    signals = strategy.generate_signals(prices)
    if not signals:
        console.print("No signals generated this cycle.")
        return

    for signal in signals:
        strategy.log_signal(signal)
        trade_record = {
            "strategy": signal.strategy,
            "ticker": signal.ticker,
            "action": signal.action,
            "quantity": signal.quantity,
            "reason": signal.reason,
            "signal_strength": signal.signal_strength,
        }

        if dry_run:
            console.print(f"[dim][DRY RUN] Would execute: {signal.action} {signal.quantity} {signal.ticker}[/dim]")
            log_trade({**trade_record, "status": "dry_run"})
            continue

        if signal.action in ("buy", "sell"):
            try:
                order = place_market_order(signal.ticker, signal.quantity, signal.action)
                console.print(f"[green]Order placed: {order.id}[/green]")
                log_trade({**trade_record, "status": "submitted", "order_id": str(order.id)})
            except Exception as e:
                console.print(f"[red]Order failed for {signal.ticker}: {e}[/red]")
                log_trade({**trade_record, "status": "failed", "error": str(e)})
        else:
            console.print(f"[yellow]Signal action '{signal.action}' requires manual/options execution[/yellow]")
            log_trade({**trade_record, "status": "manual_required"})


def start_runner(strategy_name: str, dry_run: bool = False):
    StrategyClass = STRATEGIES.get(strategy_name)
    if not StrategyClass:
        console.print(f"[red]Unknown strategy: {strategy_name}. Available: {list(STRATEGIES.keys())}[/red]")
        return

    strategy = StrategyClass()
    console.print(f"\n[bold green]Starting paper trade runner: {strategy_name}[/bold green]")
    console.print(f"Dry run: {dry_run} | Trade log: {LOGS_DIR / 'trades.jsonl'}\n")

    run_strategy_cycle(strategy, dry_run)

    # Schedule daily at market open (9:31 AM ET)
    schedule.every().monday.at("09:31").do(run_strategy_cycle, strategy, dry_run)
    schedule.every().tuesday.at("09:31").do(run_strategy_cycle, strategy, dry_run)
    schedule.every().wednesday.at("09:31").do(run_strategy_cycle, strategy, dry_run)
    schedule.every().thursday.at("09:31").do(run_strategy_cycle, strategy, dry_run)
    schedule.every().friday.at("09:31").do(run_strategy_cycle, strategy, dry_run)

    console.print("Scheduler running. Press Ctrl+C to stop.")
    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live paper trading runner")
    parser.add_argument("--strategy", required=True, choices=list(STRATEGIES.keys()))
    parser.add_argument("--dry-run", action="store_true", help="Log signals but don't place orders")
    args = parser.parse_args()
    start_runner(args.strategy, args.dry_run)
