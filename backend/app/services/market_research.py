"""Pull last-quarter fundamentals for a ticker via yfinance.

Kept deliberately dumb: no caching, no retries. Those get added once this
path is proven out end-to-end.
"""

import re

import yfinance as yf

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
    if quarterly is not None and not quarterly.empty:
        quarter_label = str(quarterly.columns[0].date())
        if "Total Revenue" in quarterly.index:
            last_quarter_revenue = quarterly.loc["Total Revenue"].iloc[0]
        if "Net Income" in quarterly.index:
            last_quarter_net_income = quarterly.loc["Net Income"].iloc[0]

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
        "quarter": quarter_label,
        "quarter_revenue": last_quarter_revenue,
        "quarter_net_income": last_quarter_net_income,
    }
