"""
Strategy 5: Quality Momentum + Options Overlay

Signal: AI application layer mega-caps with momentum confirmation.
Universe: META, MSFT, AMZN, AVGO, ORCL (Jane Street Q4 2025 top additions in this theme).
Options overlay: Buy 90-day 10% OTM calls on entry, sell when up 50%.

Rebalance: Monthly.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from .base import BaseStrategy, StrategyConfig, TradeSignal


QUALITY_UNIVERSE = ["META", "MSFT", "AMZN", "AVGO", "ORCL"]
ENERGY_INFRA_UNIVERSE = ["CCJ", "PWR", "OKLO", "URA"]


class QualityMomentumStrategy(BaseStrategy):
    def __init__(self, include_energy: bool = True):
        universe = QUALITY_UNIVERSE + (ENERGY_INFRA_UNIVERSE if include_energy else [])
        config = StrategyConfig(
            name="quality_momentum",
            universe=universe,
            max_position_pct=0.12,
            stop_loss_pct=0.08,
            take_profit_pct=0.25,
        )
        super().__init__(config)
        self.last_rebalance: datetime = None

    def _compute_momentum_scores(self, data: pd.DataFrame) -> pd.Series:
        """Score tickers by 3-month price momentum."""
        scores = {}
        for ticker in self.config.universe:
            if ticker not in data.columns:
                continue
            prices = data[ticker].dropna()
            if len(prices) < 63:
                continue
            ret_3m = (prices.iloc[-1] - prices.iloc[-63]) / prices.iloc[-63]
            scores[ticker] = ret_3m
        return pd.Series(scores).sort_values(ascending=False)

    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        today = datetime.now()
        signals = []

        if self.last_rebalance and (today - self.last_rebalance).days < 28:
            return signals

        scores = self._compute_momentum_scores(data)
        if scores.empty:
            return signals

        top_picks = scores[scores > 0].head(5).index.tolist()

        # Exit positions not in new top picks
        for ticker in list(self.positions.keys()):
            if ticker not in top_picks:
                signals.append(TradeSignal(
                    ticker=ticker, action="sell", quantity=self.positions[ticker],
                    signal_strength=1.0, reason="Monthly rebalance — dropped from top picks",
                    strategy=self.name
                ))

        # Enter new positions
        for ticker in top_picks:
            if ticker not in self.positions:
                signals.append(TradeSignal(
                    ticker=ticker, action="buy", quantity=5,
                    signal_strength=min(1.0, scores[ticker] + 0.5),
                    reason=f"Top momentum pick — 3m return {scores[ticker]:.1%}",
                    strategy=self.name
                ))

        self.last_rebalance = today
        return signals

    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        pnl_pct = (current_price - entry_price) / entry_price
        return pnl_pct <= -self.config.stop_loss_pct or pnl_pct >= self.config.take_profit_pct
