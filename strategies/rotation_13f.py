"""
Strategy 3: 13F Rotation Lag

Signal: Follow Jane Street and top quant fund quarterly 13F position changes.
Entry: 45 days after filing date (lag = signal confirmation + legal buffer).
Exit: 90 days after entry OR stop loss OR take profit.

Historical alpha: ~3-7% above SPY (academic studies on 13F lag strategies).
"""

import pandas as pd
from datetime import datetime, timedelta
from .base import BaseStrategy, StrategyConfig, TradeSignal
from data.signals.institutional_13f import JANE_STREET_Q4_2025, get_rotation_signal


class Rotation13FStrategy(BaseStrategy):
    def __init__(self):
        config = StrategyConfig(
            name="rotation_13f",
            universe=list(JANE_STREET_Q4_2025["added"].keys()),
            max_position_pct=0.15,
            stop_loss_pct=0.10,
            take_profit_pct=0.30,
        )
        super().__init__(config)
        self.signal = get_rotation_signal(JANE_STREET_Q4_2025)
        self.entry_date = datetime.strptime(self.signal["entry_after"], "%Y-%m-%d")
        self.exit_date = self.entry_date + timedelta(days=self.signal["hold_days"])

    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        today = datetime.now()
        signals = []

        if today < self.entry_date:
            print(f"[rotation_13f] Waiting for entry window: {self.entry_date.date()}")
            return signals

        if today > self.exit_date:
            # Close all positions
            for ticker in self.signal["long"]:
                if ticker in self.positions:
                    signals.append(TradeSignal(
                        ticker=ticker, action="sell", quantity=self.positions[ticker],
                        signal_strength=1.0, reason="Hold period expired",
                        strategy=self.name
                    ))
            return signals

        # Open long positions on top 13F additions
        for ticker in self.signal["long"]:
            if ticker not in self.positions:
                signals.append(TradeSignal(
                    ticker=ticker, action="buy", quantity=10,
                    signal_strength=0.8,
                    reason=f"Jane Street Q4 2025 13F top addition — entry after {self.signal['entry_after']}",
                    strategy=self.name
                ))

        return signals

    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        pnl_pct = (current_price - entry_price) / entry_price
        if pnl_pct <= -self.config.stop_loss_pct:
            return True
        if pnl_pct >= self.config.take_profit_pct:
            return True
        if datetime.now() > self.exit_date:
            return True
        return False
