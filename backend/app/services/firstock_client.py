"""Thin wrapper around the firstock SDK.

Firstock is the app's primary market-data feed: live quotes for NSE/BSE
stocks and indices, plus OHLC history from 1-minute to daily bars. Its API
only answers from the static IP whitelisted on the Firstock dashboard (SEBI
rule, 2026-04-01), which is why the backend runs on the Compute Engine VM.

Note: the SDK persists the session token to a `config.json` file in the
process's current working directory (not configurable) and reads it back
in on every subsequent call — that file is gitignored.
"""

import threading
import time
from datetime import datetime

import pyotp
from firstock import firstock

from app.config import get_settings


class FirstockError(RuntimeError):
    """Firstock call failed (auth, network, IP not whitelisted, bad symbol)."""


_login_lock = threading.Lock()
_last_login = 0.0


def login() -> dict:
    global _last_login
    settings = get_settings()
    totp = pyotp.TOTP(settings.firstock_totp_secret).now()
    result = firstock.login(
        userId=settings.firstock_user_id,
        password=settings.firstock_password,
        TOTP=totp,
        vendorCode=settings.firstock_vendor_code,
        apiKey=settings.firstock_api_key,
    )
    _last_login = time.time()
    return result


def configured() -> bool:
    return bool(get_settings().firstock_user_id)


def get_user_details() -> dict:
    settings = get_settings()
    return firstock.userDetails(settings.firstock_user_id)


def to_firstock_symbol(ticker: str) -> str:
    """Our internal tickers are yfinance-style (RELIANCE.NS); Firstock's Noren-family
    API wants NSE cash-equity symbols in the form RELIANCE-EQ."""
    return f"{ticker.removesuffix('.NS')}-EQ"


def _is_auth_error(result: dict) -> bool:
    if not isinstance(result, dict):
        return False
    status = str(result.get("status", "")).lower()
    if status != "failed":
        return False
    name = str(result.get("name", "")).upper()
    data = str(result.get("data", "")).lower()
    return name == "INVALID_CREDENTIALS" or "not loggedin" in data or "not logged in" in data


def _relogin() -> None:
    # Concurrent pollers can all hit an expired session at once; only one of
    # them logs in, the rest reuse the fresh token.
    with _login_lock:
        if time.time() - _last_login > 5:
            login()


def _call(fn, **kwargs) -> dict:
    userId = get_settings().firstock_user_id
    result = fn(userId=userId, **kwargs)
    # Auth error = expired session. None = the SDK raised and swallowed it,
    # which is what happens on a fresh server with no saved session file yet.
    # Either way, log in once and retry.
    if result is None or _is_auth_error(result):
        _relogin()
        result = fn(userId=userId, **kwargs)
    # The SDK prints exceptions and returns None instead of raising.
    if not isinstance(result, dict):
        raise FirstockError("no response from Firstock")
    if str(result.get("status", "")).lower() == "failed":
        error = result.get("error") or {}
        raise FirstockError(f"{result.get('name', 'failed')}: {error.get('message') or result.get('data') or ''}".strip())
    return result


def get_quote(trading_symbol: str, exchange: str = "NSE") -> dict:
    """Raw single quote (kept for callers that want the full order book)."""
    try:
        return _call(firstock.getQuote, exchange=exchange, tradingSymbol=trading_symbol)
    except FirstockError as e:
        return {"status": "failed", "data": str(e)}


def multi_quotes(pairs: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """(exchange, tradingSymbol) pairs -> quote dicts, one request. Symbols
    Firstock doesn't know are left out."""
    if not pairs:
        return {}
    result = _call(
        firstock.getMultiQuotes,
        dataToken=[{"exchange": ex, "tradingSymbol": sym} for ex, sym in pairs],
    )
    out = {}
    for (ex, sym), row in zip(pairs, result.get("data") or []):
        if isinstance(row, dict) and row.get("status") != "error" and row.get("lastTradedPrice") is not None:
            out[(ex, sym)] = row
    return out


def time_series(exchange: str, trading_symbol: str, start: datetime, end: datetime, interval: str) -> list[dict]:
    """OHLCV bars. interval: 1mi 2mi 3mi 5mi 10mi 15mi 30mi 1hr 1d.
    Times are IST wall-clock; each bar carries a real UTC `epochTime`."""
    fmt = "%H:%M:%S %d-%m-%Y"
    result = _call(
        firstock.timePriceSeries,
        exchange=exchange,
        tradingSymbol=trading_symbol,
        startTime=start.strftime(fmt),
        endTime=end.strftime(fmt),
        interval=interval,
    )
    return result.get("data") or []
