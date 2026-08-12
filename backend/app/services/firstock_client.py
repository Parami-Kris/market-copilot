"""Thin wrapper around the firstock SDK.

Note: the SDK persists the session token to a `config.json` file in the
process's current working directory (not configurable) and reads it back
in on every subsequent call — that file is gitignored.
"""

import pyotp
from firstock import firstock

from app.config import get_settings


def login() -> dict:
    settings = get_settings()
    totp = pyotp.TOTP(settings.firstock_totp_secret).now()
    return firstock.login(
        userId=settings.firstock_user_id,
        password=settings.firstock_password,
        TOTP=totp,
        vendorCode=settings.firstock_vendor_code,
        apiKey=settings.firstock_api_key,
    )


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


def get_quote(trading_symbol: str, exchange: str = "NSE") -> dict:
    settings = get_settings()
    result = firstock.getQuote(exchange=exchange, tradingSymbol=trading_symbol, userId=settings.firstock_user_id)
    if _is_auth_error(result):
        # session token expired or this is the first call this process — log
        # in once and retry rather than surfacing an auth error to the user.
        login()
        result = firstock.getQuote(exchange=exchange, tradingSymbol=trading_symbol, userId=settings.firstock_user_id)
    return result
