import pandas as pd
import numpy as np


def compute_metrics(trades: pd.DataFrame, initial_capital: float, final_value: float) -> dict:
    total_return = (final_value - initial_capital) / initial_capital
    results = {
        "Initial Capital": f"${initial_capital:,.0f}",
        "Final Value": f"${final_value:,.2f}",
        "Total Return": f"{total_return:.2%}",
        "Total Trades": len(trades),
    }

    sell_trades = trades[trades["action"].str.startswith("SELL")] if not trades.empty else pd.DataFrame()

    if not sell_trades.empty and "pnl" in sell_trades.columns:
        pnl = sell_trades["pnl"].dropna()
        wins = pnl[pnl > 0]
        losses = pnl[pnl <= 0]

        results["Win Rate"] = f"{len(wins) / len(pnl):.1%}" if len(pnl) > 0 else "N/A"
        results["Avg Win"] = f"${wins.mean():,.2f}" if len(wins) > 0 else "N/A"
        results["Avg Loss"] = f"${losses.mean():,.2f}" if len(losses) > 0 else "N/A"
        results["Profit Factor"] = f"{wins.sum() / abs(losses.sum()):.2f}" if losses.sum() != 0 else "N/A"
        results["Best Trade"] = f"${pnl.max():,.2f}" if len(pnl) > 0 else "N/A"
        results["Worst Trade"] = f"${pnl.min():,.2f}" if len(pnl) > 0 else "N/A"

    return results
