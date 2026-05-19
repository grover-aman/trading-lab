import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient, OptionHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, OptionChainRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.requests import MarketOrderRequest, LimitOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

load_dotenv()

_api_key = os.getenv("ALPACA_API_KEY")
_secret_key = os.getenv("ALPACA_SECRET_KEY")
_paper = os.getenv("ALPACA_PAPER_TRADE", "true").lower() == "true"


def get_trading_client() -> TradingClient:
    return TradingClient(_api_key, _secret_key, paper=_paper)


def get_data_client() -> StockHistoricalDataClient:
    return StockHistoricalDataClient(_api_key, _secret_key)


def get_option_client() -> OptionHistoricalDataClient:
    return OptionHistoricalDataClient(_api_key, _secret_key)


def get_account():
    client = get_trading_client()
    return client.get_account()


def get_bars(symbols: list[str], start: datetime, end: datetime = None, timeframe=TimeFrame.Day):
    client = get_data_client()
    end = end or datetime.now()
    req = StockBarsRequest(symbol_or_symbols=symbols, timeframe=timeframe, start=start, end=end)
    return client.get_stock_bars(req).df


def get_positions():
    client = get_trading_client()
    return client.get_all_positions()


def get_portfolio_history(period="1M"):
    client = get_trading_client()
    return client.get_portfolio_history(period=period)


def place_market_order(symbol: str, qty: float, side: str):
    client = get_trading_client()
    order_side = OrderSide.BUY if side.lower() == "buy" else OrderSide.SELL
    req = MarketOrderRequest(symbol=symbol, qty=qty, side=order_side, time_in_force=TimeInForce.DAY)
    return client.submit_order(req)


def place_limit_order(symbol: str, qty: float, side: str, limit_price: float):
    client = get_trading_client()
    order_side = OrderSide.BUY if side.lower() == "buy" else OrderSide.SELL
    req = LimitOrderRequest(
        symbol=symbol, qty=qty, side=order_side,
        time_in_force=TimeInForce.DAY, limit_price=limit_price
    )
    return client.submit_order(req)


def get_option_chain(symbol: str, expiry_date: datetime = None):
    client = get_option_client()
    expiry_date = expiry_date or (datetime.now() + timedelta(days=7))
    req = OptionChainRequest(
        underlying_symbol=symbol,
        expiration_date=expiry_date.date()
    )
    return client.get_option_chain(req)
