"""
Strategy 2: Vol Skew Expiry (Jane Street-inspired)

Signal: On Friday options expiry, when IV skew (calls vs puts) is at 90th+ percentile,
sell the rich side as a spread to collect premium.

Instruments: SPY, QQQ, XLU, XLE weekly options.
Frequency: Weekly, Friday only.
Risk: Defined-risk spreads only (no naked options).
"""

import pandas as pd
import numpy as np
from datetime import datetime
from .base import BaseStrategy, StrategyConfig, TradeSignal


EXPIRY_UNIVERSE = ["SPY", "QQQ", "XLU", "XLE"]
SKEW_PERCENTILE_THRESHOLD = 80    # enter when skew is in top 20%


class VolSkewExpiryStrategy(BaseStrategy):
    def __init__(self):
        config = StrategyConfig(
            name="vol_skew_expiry",
            universe=EXPIRY_UNIVERSE,
            max_position_pct=0.05,  # small size — options leverage
            stop_loss_pct=0.50,     # 50% of premium paid (options-specific)
            take_profit_pct=0.80,   # capture 80% of max premium
        )
        super().__init__(config)
        self.skew_history: dict[str, list[float]] = {t: [] for t in EXPIRY_UNIVERSE}

    def _is_expiry_friday(self) -> bool:
        today = datetime.now()
        return today.weekday() == 4  # Friday

    def _compute_skew(self, call_iv: float, put_iv: float) -> float:
        """Positive skew = calls rich vs puts. Negative = puts rich (typical)."""
        return call_iv - put_iv

    def _skew_percentile(self, ticker: str, current_skew: float) -> float:
        history = self.skew_history.get(ticker, [])
        if len(history) < 10:
            return 50.0
        return float(np.percentile(history, 50) < current_skew) * 100

    def record_skew(self, ticker: str, call_iv: float, put_iv: float):
        skew = self._compute_skew(call_iv, put_iv)
        self.skew_history[ticker].append(skew)
        if len(self.skew_history[ticker]) > 52:  # keep 1 year of weekly readings
            self.skew_history[ticker].pop(0)

    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        signals = []

        if not self._is_expiry_friday():
            return signals

        # data should contain columns: {ticker}_call_iv, {ticker}_put_iv
        for ticker in EXPIRY_UNIVERSE:
            call_col = f"{ticker}_call_iv"
            put_col = f"{ticker}_put_iv"

            if call_col not in data.columns or put_col not in data.columns:
                continue

            call_iv = data[call_col].iloc[-1]
            put_iv = data[put_col].iloc[-1]
            self.record_skew(ticker, call_iv, put_iv)

            skew = self._compute_skew(call_iv, put_iv)
            pct = self._skew_percentile(ticker, skew)

            if pct >= SKEW_PERCENTILE_THRESHOLD and skew > 0:
                # Calls are rich — sell call spread
                signals.append(TradeSignal(
                    ticker=ticker, action="sell_call_spread",
                    quantity=1,
                    signal_strength=pct / 100,
                    reason=f"Call IV rich ({call_iv:.1%} vs put {put_iv:.1%}), skew pct={pct:.0f}th",
                    strategy=self.name
                ))
            elif pct <= (100 - SKEW_PERCENTILE_THRESHOLD) and skew < 0:
                # Puts are rich — sell put spread
                signals.append(TradeSignal(
                    ticker=ticker, action="sell_put_spread",
                    quantity=1,
                    signal_strength=(100 - pct) / 100,
                    reason=f"Put IV rich ({put_iv:.1%} vs call {call_iv:.1%}), skew pct={pct:.0f}th",
                    strategy=self.name
                ))

        return signals

    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        # Options expire same day — managed at execution level
        return True
