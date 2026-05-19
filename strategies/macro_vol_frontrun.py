"""
Strategy 4: Macro Vol Front-Run

Signal: Buy vol 2 days before known high-impact macro events.
Events: Fed decisions, CPI/PPI releases, major earnings (NVDA, MSFT, AAPL).
Instruments: VIX calls, UVXY shares, or ATM straddles on SPY.

Logic: Implied vol typically under-prices realized vol before macro events.
Exit: Day-of or day-after the event when vol spikes.
"""

import pandas as pd
from datetime import datetime, timedelta
from .base import BaseStrategy, StrategyConfig, TradeSignal


# Known 2026 macro event dates — update quarterly
# Source: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
MACRO_EVENTS_2026 = [
    {"date": "2026-01-28", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-03-18", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-05-06", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-06-17", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-07-29", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-09-16", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-11-04", "event": "FOMC Decision", "impact": "high"},
    {"date": "2026-12-16", "event": "FOMC Decision", "impact": "high"},
]

PRE_EVENT_DAYS = 2   # enter N days before event
POST_EVENT_DAYS = 1  # exit N days after event


class MacroVolFrontRunStrategy(BaseStrategy):
    def __init__(self):
        config = StrategyConfig(
            name="macro_vol_frontrun",
            universe=["UVXY", "VIX"],
            max_position_pct=0.05,
            stop_loss_pct=0.40,
            take_profit_pct=1.00,  # vol can double or more
        )
        super().__init__(config)

    def _next_event(self) -> dict | None:
        today = datetime.now().date()
        for event in sorted(MACRO_EVENTS_2026, key=lambda x: x["date"]):
            event_date = datetime.strptime(event["date"], "%Y-%m-%d").date()
            if event_date >= today:
                return {**event, "event_date": event_date}
        return None

    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        signals = []
        today = datetime.now().date()
        next_event = self._next_event()

        if not next_event:
            return signals

        event_date = next_event["event_date"]
        days_to_event = (event_date - today).days

        if days_to_event == PRE_EVENT_DAYS:
            # Enter: buy UVXY (leveraged VIX ETF) 2 days before
            signals.append(TradeSignal(
                ticker="UVXY", action="buy", quantity=20,
                signal_strength=0.85,
                reason=f"{next_event['event']} in {days_to_event} days ({event_date}) — pre-event vol buy",
                strategy=self.name
            ))

        elif days_to_event <= -POST_EVENT_DAYS:
            # Exit: event passed, vol spike likely realized
            if "UVXY" in self.positions:
                signals.append(TradeSignal(
                    ticker="UVXY", action="sell", quantity=self.positions["UVXY"],
                    signal_strength=1.0,
                    reason=f"Post-event exit: {next_event['event']} passed",
                    strategy=self.name
                ))

        return signals

    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        pnl_pct = (current_price - entry_price) / entry_price
        return pnl_pct <= -self.config.stop_loss_pct or pnl_pct >= self.config.take_profit_pct
