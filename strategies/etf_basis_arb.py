"""
Strategy 1: ETF Basis Arb

Signal: When ETF trades at significant premium/discount to NAV, trade the spread.
Jane Street does this at 41% of bond ETF volume. We do it at stock/sector ETFs.

Target ETFs: XLU (utilities), URA (uranium), XLE (energy), TLT (bonds).
Threshold: 0.5%+ premium/discount to trigger.
Exit: When basis closes to <0.1%.

Note: True ETF-NAV arb requires AP (authorized participant) access for creation/redemption.
Our version: trade ETF vs top-3 holdings as a proxy spread.
"""

import pandas as pd
import numpy as np
from datetime import datetime
from .base import BaseStrategy, StrategyConfig, TradeSignal
from data.alpaca_client import get_bars


# ETF → top 3 underlying holdings (by weight) for proxy arb
ETF_COMPONENTS = {
    "XLU": ["NEE", "SO", "DUK"],        # Utilities
    "URA": ["CCJ", "NXE", "DNN"],       # Uranium
    "XLE": ["XOM", "CVX", "COP"],       # Energy
    "TLT": ["GOVT", "IEF", "SHY"],      # Bonds (ETF proxy)
}

PREMIUM_THRESHOLD = 0.005   # 0.5% — enter arb
CLOSE_THRESHOLD = 0.001     # 0.1% — exit arb


class ETFBasisArbStrategy(BaseStrategy):
    def __init__(self):
        config = StrategyConfig(
            name="etf_basis_arb",
            universe=list(ETF_COMPONENTS.keys()),
            max_position_pct=0.20,
            stop_loss_pct=0.03,
            take_profit_pct=0.015,   # small target — arb strategies are tight
        )
        super().__init__(config)
        self.spreads: dict[str, float] = {}

    def _compute_etf_basis(self, etf: str, data: pd.DataFrame) -> float | None:
        """
        Estimate ETF premium/discount: ETF price vs equal-weight components.
        Positive = ETF trading rich vs components.
        """
        components = ETF_COMPONENTS.get(etf, [])
        all_tickers = [etf] + components
        missing = [t for t in all_tickers if t not in data.columns]
        if missing:
            return None

        etf_price = data[etf].iloc[-1]
        component_prices = [data[c].iloc[-1] for c in components]
        nav_proxy = np.mean(component_prices)

        if nav_proxy == 0:
            return None

        # Normalize: basis = (ETF - NAV) / NAV
        return (etf_price - nav_proxy) / nav_proxy

    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        signals = []

        for etf in self.config.universe:
            basis = self._compute_etf_basis(etf, data)
            if basis is None:
                continue

            self.spreads[etf] = basis

            if basis > PREMIUM_THRESHOLD:
                # ETF trading rich — short ETF, buy components (or just avoid)
                signals.append(TradeSignal(
                    ticker=etf, action="sell", quantity=5,
                    signal_strength=min(1.0, basis / 0.02),
                    reason=f"ETF premium to NAV: {basis:.2%} — basis arb short ETF",
                    strategy=self.name
                ))
                for comp in ETF_COMPONENTS[etf]:
                    signals.append(TradeSignal(
                        ticker=comp, action="buy", quantity=2,
                        signal_strength=min(1.0, basis / 0.02),
                        reason=f"ETF basis arb — long {comp} vs short {etf}",
                        strategy=self.name
                    ))

            elif basis < -PREMIUM_THRESHOLD:
                # ETF trading cheap — buy ETF, sell components
                signals.append(TradeSignal(
                    ticker=etf, action="buy", quantity=5,
                    signal_strength=min(1.0, abs(basis) / 0.02),
                    reason=f"ETF discount to NAV: {basis:.2%} — basis arb long ETF",
                    strategy=self.name
                ))

        return signals

    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        pnl_pct = abs((current_price - entry_price) / entry_price)
        # Exit when basis closes or stop hit
        etf = ticker if ticker in self.spreads else None
        if etf and abs(self.spreads.get(etf, 1.0)) < CLOSE_THRESHOLD:
            return True
        return pnl_pct >= self.config.take_profit_pct or pnl_pct <= -self.config.stop_loss_pct
