"""Pull last-quarter fundamentals for a ticker via yfinance.

Kept deliberately dumb: no caching, no retries. Those get added once this
path is proven out end-to-end.
"""

import re

import pandas as pd
import yfinance as yf

# Results land ~45-60 days after a quarter ends; past ~6 months, a newer one is missing.
STALE_QUARTER_DAYS = 185

# Common finance abbreviations that look like tickers but aren't ones we can
# look up — without this, "what's the P/E on TSLA" would treat "PE" as a
# second candidate ticker.
_NOT_TICKERS = {
    "PE", "EPS", "ROE", "ROI", "YOY", "QOQ", "CEO", "CFO", "IPO", "ETF",
    "NSE", "BSE", "SEBI", "USD", "IE", "UK", "US", "AI", "I",
}
# NSE tickers run longer than US ones (RELIANCE, TATASTEEL, BAJFINANCE), so
# the cap is generous; hyphens are allowed for names like BAJAJ-AUTO.
_TICKER_RE = re.compile(r"\$?\b[A-Z][A-Z-]{0,11}\b")


def extract_ticker(query: str) -> str | None:
    # "P/E" splits into standalone "P" and "E" tokens across the slash, and
    # "P" happens to be a real ticker (Pactiv Evergreen) — without this, "what
    # does P/E mean?" silently returns fundamentals for the wrong company.
    query = re.sub(r"\bP/E\b", "", query, flags=re.IGNORECASE)
    for match in _TICKER_RE.findall(query):
        candidate = match.lstrip("$")
        if candidate not in _NOT_TICKERS:
            return candidate
    return None


def fetch_fundamentals(ticker: str) -> dict:
    stock = yf.Ticker(ticker)
    info = stock.info
    if not info or info.get("regularMarketPrice") is None and info.get("currentPrice") is None:
        return {"error": f"no data found for ticker '{ticker}'"}

    quarterly = stock.quarterly_income_stmt
    last_quarter_revenue = None
    last_quarter_net_income = None
    quarter_label = None
    quarter_age_days = None
    if quarterly is not None and not quarterly.empty:
        # Newest column that actually has figures (Yahoo pads with NaN columns).
        filled = [c for c in quarterly.columns if "Total Revenue" in quarterly.index and pd.notna(quarterly.at["Total Revenue", c])]
        column = filled[0] if filled else quarterly.columns[0]
        quarter_label = str(column.date())
        quarter_age_days = (pd.Timestamp.now() - pd.Timestamp(column)).days
        if "Total Revenue" in quarterly.index:
            last_quarter_revenue = quarterly.at["Total Revenue", column]
        if "Net Income" in quarterly.index:
            last_quarter_net_income = quarterly.at["Net Income", column]

    return {
        "ticker": ticker,
        "company_name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "current_price": info.get("currentPrice") or info.get("regularMarketPrice"),
        "market_cap": info.get("marketCap"),
        "trailing_pe": info.get("trailingPE"),
        "forward_pe": info.get("forwardPE"),
        "trailing_eps": info.get("trailingEps"),
        "profit_margin": info.get("profitMargins"),
        "analyst_recommendation": info.get("recommendationKey"),
        "analyst_target_mean_price": info.get("targetMeanPrice"),
        # Price, market cap, EPS and target are in the trading currency; the
        # income statement can be in another (INFY.NS trades in INR but
        # reports in USD), so revenue/net income carry their own.
        "currency": info.get("currency"),
        "financial_currency": info.get("financialCurrency") or info.get("currency"),
        "quarter": quarter_label,
        "quarter_revenue": last_quarter_revenue,
        "quarter_net_income": last_quarter_net_income,
        # Yahoo's statements lag badly for some companies (HDFC Bank stopped
        # at Jun 2025): a quarter ending over ~6 months ago isn't "latest
        # results" any more, and the card and narration have to say so.
        "quarter_stale": quarter_age_days is not None and quarter_age_days > STALE_QUARTER_DAYS,
    }


def search_symbol(name: str, prefer_nse: bool = True) -> str | None:
    """Resolve a company name to a current yfinance symbol via Yahoo search —
    the fallback for tickers that have changed since the router learned them."""
    try:
        quotes = yf.Search(name, max_results=8).quotes
    except Exception:
        return None
    equities = [q for q in quotes if q.get("quoteType") == "EQUITY" and q.get("symbol")]
    if prefer_nse:
        nse = [q for q in equities if q["symbol"].endswith(".NS")]
        equities = nse or equities
    return equities[0]["symbol"] if equities else None

