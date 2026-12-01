"""Live-ish market data for the app's market screens, from Yahoo Finance via
yfinance (NSE indices and stocks arrive with a delay of roughly a minute).

Every function is cached for a few seconds: the frontend polls, and one
upstream request per cache window serves every open tab.
"""

import threading
import time
from collections.abc import Callable
from datetime import datetime, time as dtime
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from ml.universe import TICKER_TO_SECTOR

IST = ZoneInfo("Asia/Kolkata")

INDICES: dict[str, str] = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "SENSEX",
    "^NSEBANK": "BANK NIFTY",
    "^INDIAVIX": "INDIA VIX",
}

# What people (and the LLM router) call the indices -> Yahoo symbol.
INDEX_ALIASES: dict[str, str] = {
    "NIFTY": "^NSEI", "NIFTY50": "^NSEI", "NIFTYFIFTY": "^NSEI", "NSEI": "^NSEI",
    "SENSEX": "^BSESN", "BSESN": "^BSESN",
    "BANKNIFTY": "^NSEBANK", "NIFTYBANK": "^NSEBANK", "NSEBANK": "^NSEBANK",
    "INDIAVIX": "^INDIAVIX", "VIX": "^INDIAVIX",
}

# ticker -> display name for the stock universe (same 50 the risk model covers).
STOCK_NAMES: dict[str, str] = {
    "TCS": "Tata Consultancy Services", "INFY": "Infosys", "HCLTECH": "HCL Technologies",
    "WIPRO": "Wipro", "TECHM": "Tech Mahindra", "COFORGE": "Coforge", "HDFCBANK": "HDFC Bank",
    "ICICIBANK": "ICICI Bank", "KOTAKBANK": "Kotak Mahindra Bank", "AXISBANK": "Axis Bank",
    "SBIN": "State Bank of India", "INDUSINDBK": "IndusInd Bank", "RELIANCE": "Reliance Industries",
    "ONGC": "ONGC", "BPCL": "Bharat Petroleum", "COALINDIA": "Coal India", "MARUTI": "Maruti Suzuki",
    "TMPV": "Tata Motors", "M&M": "Mahindra & Mahindra", "BAJAJ-AUTO": "Bajaj Auto",
    "EICHERMOT": "Eicher Motors", "HEROMOTOCO": "Hero MotoCorp", "HINDUNILVR": "Hindustan Unilever",
    "ITC": "ITC", "NESTLEIND": "Nestle India", "BRITANNIA": "Britannia",
    "TATACONSUM": "Tata Consumer Products", "SUNPHARMA": "Sun Pharma", "CIPLA": "Cipla",
    "DRREDDY": "Dr. Reddy's", "DIVISLAB": "Divi's Laboratories", "APOLLOHOSP": "Apollo Hospitals",
    "TATASTEEL": "Tata Steel", "JSWSTEEL": "JSW Steel", "HINDALCO": "Hindalco",
    "ULTRACEMCO": "UltraTech Cement", "GRASIM": "Grasim", "LT": "Larsen & Toubro",
    "BAJFINANCE": "Bajaj Finance", "BAJAJFINSV": "Bajaj Finserv", "HDFCLIFE": "HDFC Life",
    "SBILIFE": "SBI Life", "BHARTIARTL": "Bharti Airtel", "POWERGRID": "Power Grid", "NTPC": "NTPC",
    "ASIANPAINT": "Asian Paints", "TITAN": "Titan", "ADANIENT": "Adani Enterprises",
    "ADANIPORTS": "Adani Ports", "UPL": "UPL",
}
assert set(STOCK_NAMES) == set(TICKER_TO_SECTOR), "STOCK_NAMES out of sync with ml/universe.py"

# Range -> (yfinance period, interval).
RANGES: dict[str, tuple[str, str]] = {
    "1D": ("1d", "1m"),
    "1W": ("5d", "5m"),
    "1M": ("1mo", "30m"),
    "6M": ("6mo", "1d"),
    "1Y": ("1y", "1d"),
    "5Y": ("5y", "1wk"),
}

T = TypeVar("T")
_cache: dict[Any, tuple[float, Any]] = {}
_locks: dict[Any, threading.Lock] = {}
_locks_guard = threading.Lock()


def cached(key: Any, ttl: float, fetch: Callable[[], T]) -> T:
    """TTL cache with one in-flight fetch per key: concurrent pollers wait for
    the same upstream call instead of each starting one. A failed refresh
    serves the last good value if there is one."""
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        try:
            value = fetch()
        except Exception:
            if hit:
                return hit[1]
            raise
        _cache[key] = (time.time(), value)
        return value


def to_yf_symbol(symbol: str) -> str:
    """App symbol -> yfinance symbol: indices and suffixed symbols pass
    through, bare universe tickers get .NS."""
    symbol = symbol.strip().upper()
    alias = INDEX_ALIASES.get(symbol.lstrip("^").replace(" ", "").replace("_", "").replace("-", ""))
    if alias:
        return alias
    if symbol.startswith("^") or "." in symbol:
        return symbol
    return f"{symbol}.NS" if symbol in STOCK_NAMES else symbol


def display_name(yf_symbol: str) -> str:
    if yf_symbol in INDICES:
        return INDICES[yf_symbol]
    return STOCK_NAMES.get(yf_symbol.removesuffix(".NS"), yf_symbol.removesuffix(".NS"))


def market_status(now: datetime | None = None) -> dict:
    """NSE regular session, Mon-Fri 09:15-15:30 IST. Exchange holidays aren't
    modelled; the quotes' own timestamps show when data has stopped moving."""
    now = (now or datetime.now(IST)).astimezone(IST)
    is_open = now.weekday() < 5 and dtime(9, 15) <= now.time() <= dtime(15, 30)
    return {"open": is_open, "now": now.isoformat(timespec="seconds")}


def _closes(frame: pd.DataFrame, symbol: str) -> pd.Series:
    if isinstance(frame.columns, pd.MultiIndex):
        if ("Close", symbol) not in frame.columns:
            return pd.Series(dtype=float)
        return frame[("Close", symbol)].dropna()
    return frame["Close"].dropna() if "Close" in frame else pd.Series(dtype=float)


def _download(symbols: list[str], period: str, interval: str) -> pd.DataFrame:
    return yf.download(
        symbols, period=period, interval=interval, progress=False, auto_adjust=False, group_by="column", threads=True
    )


def _quotes(symbols: tuple[str, ...]) -> list[dict]:
    daily = _download(list(symbols), "10d", "1d")
    intraday = _download(list(symbols), "1d", "2m")
    out = []
    for symbol in symbols:
        days = _closes(daily, symbol)
        bars = _closes(intraday, symbol)
        if days.empty:
            continue
        last = float(bars.iloc[-1]) if not bars.empty else float(days.iloc[-1])
        session = (bars.index[-1] if not bars.empty else days.index[-1]).date()
        before = days[[d.date() < session for d in days.index]]
        prev_close = float(before.iloc[-1]) if not before.empty else float(days.iloc[0])
        updated = bars.index[-1] if not bars.empty else days.index[-1]
        out.append(
            {
                "symbol": symbol,
                "name": display_name(symbol),
                "last": round(last, 2),
                "prev_close": round(prev_close, 2),
                "change": round(last - prev_close, 2),
                "change_pct": round((last / prev_close - 1) * 100, 2),
                "updated": pd.Timestamp(updated).isoformat(),
                "series": [round(float(v), 2) for v in bars.tolist()][-200:],
            }
        )
    return out


def live_quotes(symbols: list[str]) -> list[dict]:
    key = tuple(sorted({to_yf_symbol(s) for s in symbols}))
    return cached(("quotes", key), 8, lambda: _quotes(key))


def index_quotes() -> list[dict]:
    order = list(INDICES)
    quotes = {q["symbol"]: q for q in live_quotes(order)}
    return [quotes[s] for s in order if s in quotes]


def _movers() -> list[dict]:
    symbols = [f"{t}.NS" for t in STOCK_NAMES]
    daily = _download(symbols, "10d", "1d")
    out = []
    for symbol in symbols:
        days = _closes(daily, symbol)
        if len(days) < 2:
            continue
        last, prev = float(days.iloc[-1]), float(days.iloc[-2])
        week_ago = float(days.iloc[-6]) if len(days) >= 6 else float(days.iloc[0])
        ticker = symbol.removesuffix(".NS")
        out.append(
            {
                "symbol": symbol,
                "ticker": ticker,
                "name": STOCK_NAMES[ticker],
                "sector": TICKER_TO_SECTOR[ticker],
                "last": round(last, 2),
                "change": round(last - prev, 2),
                "change_pct": round((last / prev - 1) * 100, 2),
                "change_5d_pct": round((last / week_ago - 1) * 100, 2),
            }
        )
    return out


def stock_movers() -> list[dict]:
    """Day change for every universe stock (daily bars include today's live
    partial bar during market hours)."""
    return cached("movers", 20, _movers)


def _chart(symbol: str, range_: str) -> list[dict]:
    period, interval = RANGES[range_]
    hist = yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=False)
    hist = hist.dropna(subset=["Close"])
    return [
        {
            "t": int(ts.timestamp()),
            "o": round(float(row.Open), 2),
            "h": round(float(row.High), 2),
            "l": round(float(row.Low), 2),
            "c": round(float(row.Close), 2),
            "v": int(row.Volume) if pd.notna(row.Volume) else 0,
        }
        for ts, row in hist.iterrows()
    ]


def chart(symbol: str, range_: str) -> list[dict]:
    if range_ not in RANGES:
        raise ValueError(f"unknown range {range_!r}")
    yf_symbol = to_yf_symbol(symbol)
    ttl = 10 if range_ == "1D" else 60 if range_ in ("1W", "1M") else 1800
    return cached(("chart", yf_symbol, range_), ttl, lambda: _chart(yf_symbol, range_))


def _profile(symbol: str) -> dict:
    info = yf.Ticker(symbol).info or {}
    return {
        "long_name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "currency": info.get("currency"),
        "market_cap": info.get("marketCap"),
        "trailing_pe": info.get("trailingPE"),
        "dividend_yield": info.get("dividendYield"),
        "week52_high": info.get("fiftyTwoWeekHigh"),
        "week52_low": info.get("fiftyTwoWeekLow"),
    }


def _session(symbol: str) -> dict:
    bars = yf.Ticker(symbol).history(period="1d", interval="1m", auto_adjust=False).dropna(subset=["Close"])
    if bars.empty:
        return {}
    return {
        "open": round(float(bars["Open"].iloc[0]), 2),
        "high": round(float(bars["High"].max()), 2),
        "low": round(float(bars["Low"].min()), 2),
        "volume": int(bars["Volume"].sum()),
    }


def instrument(symbol: str) -> dict:
    """Quote + day stats + slow-moving profile for one index or stock."""
    yf_symbol = to_yf_symbol(symbol)
    quotes = live_quotes([yf_symbol])
    if not quotes:
        raise LookupError(f"no market data for {symbol}")
    quote = quotes[0]
    profile = cached(("profile", yf_symbol), 1800, lambda: _profile(yf_symbol))
    session = cached(("session", yf_symbol), 15, lambda: _session(yf_symbol))
    ticker = yf_symbol.removesuffix(".NS")
    return {
        **quote,
        **session,
        **profile,
        "kind": "index" if yf_symbol in INDICES else "stock",
        "ticker": ticker,
        "exchange": "NSE" if yf_symbol.endswith(".NS") or yf_symbol in ("^NSEI", "^NSEBANK", "^INDIAVIX") else (
            "BSE" if yf_symbol == "^BSESN" else None
        ),
        "in_risk_universe": ticker in STOCK_NAMES,
        "universe_sector": TICKER_TO_SECTOR.get(ticker),
        "status": market_status(),
    }


def universe() -> list[dict]:
    """Everything the search box can jump to."""
    indices = [{"symbol": s, "ticker": s, "name": n, "kind": "index", "sector": None} for s, n in INDICES.items()]
    stocks = [
        {"symbol": f"{t}.NS", "ticker": t, "name": n, "kind": "stock", "sector": TICKER_TO_SECTOR[t]}
        for t, n in STOCK_NAMES.items()
    ]
    return indices + stocks
