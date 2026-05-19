# trading-lab

Algorithmic trading research and paper trading system. Inspired by institutional strategies (Jane Street 13F rotation, volatility skew, ETF arbitrage), built for systematic validation before going live.

## What We're Building

A personal trading lab that:
1. Pulls signal data from multiple sources (Alpaca, Capitol Trades, 13F filings, options flow)
2. Runs strategy backtests against historical data
3. Paper trades live via Alpaca with simulated capital
4. Tracks live performance for publishing to tradeaiedge.com and X

## The 5 Core Strategies

| # | Strategy | Signal Source | Instrument | Frequency |
|---|---|---|---|---|
| 1 | **ETF Basis Arb** | ETF NAV vs underlying | XLU, URA, TLT | Daily |
| 2 | **Vol Skew Expiry** | IV skew at options expiry | SPY/QQQ weekly options | Weekly (Fri) |
| 3 | **13F Rotation Lag** | Jane Street + top hedge fund 13F filings | Top 5 new additions, 45-day lag | Quarterly |
| 4 | **Macro Vol Front-Run** | Fed/CPI/earnings calendar | VIX calls, UVXY | Event-driven |
| 5 | **Quality Momentum** | 13F rotation signal + earnings momentum | META, MSFT, AMZN, AVGO, ORCL | Monthly |

## Theme Focus: AI Energy Infrastructure

Primary macro thesis: AI compute growth is constrained by physical power infrastructure, not chips.

Key names to watch:
- **Nuclear**: CCJ (Cameco), OKLO, SMR (NuScale), URA ETF
- **Grid builders**: PWR (Quanta), MYRG, IESC, PRIM
- **Signals**: Congressional trades on energy bills, nuclear PPA announcements, hyperscaler capex guidance

## Tech Stack

```
Data Sources:
├── Alpaca API          — equity + options data, paper trading execution
├── Polygon.io          — minute-level historical intraday data
├── Capitol Trades      — congressional stock trades (free API)
├── WisdomWhale / SEC   — quarterly 13F filings (hedge fund positions)
└── CBOE                — free VIX historical + options expiry data

Strategy Engine:
├── Python 3.11+
├── pandas / numpy      — data manipulation
├── backtrader          — backtesting framework
├── alpaca-trade-api    — execution + data
└── ta-lib              — technical indicators

Paper Trading:
└── Alpaca Paper Account — production-identical API, free forever

Natural Language Trading:
└── Alpaca MCP Server   — trade via Claude / Cursor in plain English

Dashboard (future):
└── tradeaiedge.com     — Next.js frontend (../tradeaiedge)
```

## Project Structure

```
trading-lab/
├── strategies/         # Strategy implementations
│   ├── base.py         # BaseStrategy class
│   ├── etf_basis_arb.py
│   ├── vol_skew_expiry.py
│   ├── rotation_13f.py
│   ├── macro_vol_frontrun.py
│   └── quality_momentum.py
├── data/               # Data clients + signal fetchers
│   ├── alpaca_client.py
│   └── signals/
│       ├── capitol_trades.py
│       ├── institutional_13f.py
│       └── options_flow.py
├── backtest/           # Backtesting engine
│   ├── engine.py
│   └── metrics.py
├── paper_trade/        # Live paper trading runner
│   └── runner.py
├── config/             # Config + MCP setup
│   └── mcp_config.json
├── notebooks/          # Jupyter analysis notebooks
├── scripts/            # One-off data fetch/analysis scripts
├── .env.example        # Required environment variables
└── requirements.txt
```

## Setup

### 1. Clone and install

```bash
cd /Users/amangrover/aman/trading-lab
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in your Alpaca API keys (paper trading keys)
```

### 3. Run a backtest

```bash
python -m backtest.engine --strategy rotation_13f --start 2023-01-01 --end 2025-01-01
```

### 4. Start paper trading

```bash
python -m paper_trade.runner --strategy quality_momentum
```

### 5. Natural language trading via Alpaca MCP

Add to Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "alpaca": {
      "command": "uvx",
      "args": ["alpaca-mcp-server"],
      "env": {
        "ALPACA_API_KEY": "your_paper_key",
        "ALPACA_SECRET_KEY": "your_paper_secret",
        "ALPACA_PAPER_TRADE": "true"
      }
    }
  }
}
```

Then in Claude: *"Show me my paper trading portfolio"*, *"Buy 10 shares of CCJ"*, *"What are the top movers in energy today?"*

## Workflow

```
Week 1-4:   Backtest Strategy 3 (13F Rotation) and 5 (Quality Momentum)
            Equity only, no options. Validate 2020–2025 historical data.

Week 5-8:   Add Strategy 2 (Vol Skew) as options overlay.
            Paper trade live on Alpaca.

Week 9+:    Post live paper trading dashboard to tradeaiedge.com.
            Start publishing weekly trade logs on X.
```

## Performance Tracking

All live paper trades logged to `logs/trades.jsonl`. Metrics:
- Sharpe ratio (target > 1.5)
- Max drawdown (limit < 15%)
- Win rate per strategy
- Alpha vs SPY benchmark

## Notes

- Paper trading only until 6-month live track record established
- Options strategies require Level 2 options approval on Alpaca live account
- 13F data has 45-day filing lag — built into rotation strategy by design
- Congressional trade data: 30–45 day disclosure lag (legal requirement), factor in accordingly
