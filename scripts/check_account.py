"""Quick sanity check — verifies your Alpaca API keys work and shows account status."""

from data.alpaca_client import get_account, get_positions
from rich.console import Console
from rich.table import Table

console = Console()

def main():
    try:
        account = get_account()
        console.print("\n[bold green]Alpaca Account Connected[/bold green]")
        console.print(f"  Status:          {account.status}")
        console.print(f"  Portfolio Value: ${float(account.portfolio_value):,.2f}")
        console.print(f"  Cash:            ${float(account.cash):,.2f}")
        console.print(f"  Buying Power:    ${float(account.buying_power):,.2f}")
        console.print(f"  Paper Trading:   {account.account_number.startswith('PA')}")

        positions = get_positions()
        if positions:
            table = Table(title="Open Positions")
            table.add_column("Ticker")
            table.add_column("Qty")
            table.add_column("Current Price")
            table.add_column("Unrealized P&L")
            for p in positions:
                table.add_row(
                    p.symbol,
                    str(p.qty),
                    f"${float(p.current_price):,.2f}",
                    f"${float(p.unrealized_pl):,.2f}"
                )
            console.print(table)
        else:
            console.print("\n[dim]No open positions (paper trading account is fresh)[/dim]")

    except Exception as e:
        console.print(f"[red]Connection failed: {e}[/red]")
        console.print("[yellow]Check your .env file — ALPACA_API_KEY and ALPACA_SECRET_KEY[/yellow]")

if __name__ == "__main__":
    main()
