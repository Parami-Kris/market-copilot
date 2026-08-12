"""Training universe for the risk model: a snapshot of large NSE-listed stocks
grouped by sector (used for the sector-correlation feature), plus benchmark/macro
tickers. Not the live, official Nifty 50 membership list -- a fixed snapshot is
fine for a training universe, we're not tracking index reconstitution here.
"""

BENCHMARK = "^NSEI"  # Nifty 50 index
VOL_INDEX = "^INDIAVIX"  # India VIX

SECTORS: dict[str, list[str]] = {
    "IT": ["TCS", "INFY", "HCLTECH", "WIPRO", "TECHM", "COFORGE"],
    "BANKING": ["HDFCBANK", "ICICIBANK", "KOTAKBANK", "AXISBANK", "SBIN", "INDUSINDBK"],
    "ENERGY": ["RELIANCE", "ONGC", "BPCL", "COALINDIA"],
    "AUTO": ["MARUTI", "TMPV", "M&M", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO"],
    "FMCG": ["HINDUNILVR", "ITC", "NESTLEIND", "BRITANNIA", "TATACONSUM"],
    "PHARMA": ["SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB", "APOLLOHOSP"],
    "METALS": ["TATASTEEL", "JSWSTEEL", "HINDALCO"],
    "CEMENT_CONSTRUCTION": ["ULTRACEMCO", "GRASIM", "LT"],
    "FINANCIAL_SERVICES": ["BAJFINANCE", "BAJAJFINSV", "HDFCLIFE", "SBILIFE"],
    "UTILITIES_TELECOM": ["BHARTIARTL", "POWERGRID", "NTPC"],
    "CONSUMER_INDUSTRIAL": ["ASIANPAINT", "TITAN", "ADANIENT", "ADANIPORTS", "UPL"],
}

TICKER_TO_SECTOR: dict[str, str] = {
    ticker: sector for sector, tickers in SECTORS.items() for ticker in tickers
}


def nse_symbol(ticker: str) -> str:
    """NSE ticker -> yfinance symbol (adds the .NS suffix)."""
    return f"{ticker}.NS"


def all_tickers() -> list[str]:
    return list(TICKER_TO_SECTOR.keys())
