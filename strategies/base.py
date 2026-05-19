from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
import pandas as pd


@dataclass
class TradeSignal:
    ticker: str
    action: str          # "buy" | "sell" | "hold"
    quantity: float
    signal_strength: float   # 0.0 to 1.0
    reason: str
    strategy: str
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class StrategyConfig:
    name: str
    universe: list[str]
    max_position_pct: float = 0.10   # max 10% of portfolio per position
    stop_loss_pct: float = 0.08      # 8% stop loss
    take_profit_pct: float = 0.25    # 25% take profit
    paper_trade: bool = True


class BaseStrategy(ABC):
    def __init__(self, config: StrategyConfig):
        self.config = config
        self.name = config.name
        self.positions: dict[str, float] = {}

    @abstractmethod
    def generate_signals(self, data: pd.DataFrame) -> list[TradeSignal]:
        """Generate buy/sell signals from market data and alt data inputs."""
        ...

    @abstractmethod
    def should_exit(self, ticker: str, current_price: float, entry_price: float) -> bool:
        """Determine if an existing position should be exited."""
        ...

    def apply_position_limits(self, signals: list[TradeSignal], portfolio_value: float) -> list[TradeSignal]:
        valid = []
        for signal in signals:
            if signal.action == "buy":
                max_dollars = portfolio_value * self.config.max_position_pct
                signal.quantity = min(signal.quantity, max_dollars / 1.0)  # price injected at execution
            valid.append(signal)
        return valid

    def log_signal(self, signal: TradeSignal):
        print(f"[{signal.timestamp:%Y-%m-%d %H:%M}] {signal.strategy} | {signal.action.upper()} {signal.ticker} "
              f"qty={signal.quantity:.2f} strength={signal.signal_strength:.2f} | {signal.reason}")
