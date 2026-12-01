"""Historical OHLCV pull + local parquet cache, via yfinance.

Run directly to (re)populate the cache: `python -m ml.data`
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import yfinance as yf

from ml.universe import BENCHMARK, VOL_INDEX, all_tickers, nse_symbol

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "historical"
DEFAULT_START = "2015-01-01"


def _cache_path(symbol: str) -> Path:
    safe = symbol.replace("^", "IDX_").replace("&", "AND")
    return CACHE_DIR / f"{safe}.parquet"


def fetch_symbol(
    symbol: str, start: str = DEFAULT_START, force: bool = False, max_age_hours: float | None = None
) -> pd.DataFrame:
    """Download (or load from cache) daily OHLCV for one yfinance symbol.

    max_age_hours=None trusts the cache forever (training: reproducible
    inputs); live inference passes a window so predictions track the market.
    """
    path = _cache_path(symbol)
    if path.exists() and not force:
        age_hours = (time.time() - path.stat().st_mtime) / 3600
        if max_age_hours is None or age_hours <= max_age_hours:
            return pd.read_parquet(path)

    df = yf.Ticker(symbol).history(start=start, interval="1d", auto_adjust=True)
    if df.empty:
        if path.exists():
            # A failed refresh shouldn't take the symbol offline — keep
            # serving the last good copy.
            return pd.read_parquet(path)
        raise ValueError(f"yfinance returned no data for {symbol}")
    df = df[["Open", "High", "Low", "Close", "Volume"]]
    df.index.name = "date"
    df.index = df.index.tz_localize(None)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    return df


def fetch_universe(
    start: str = DEFAULT_START, force: bool = False, max_age_hours: float | None = None
) -> dict[str, pd.DataFrame]:
    """Fetch OHLCV for every stock in the training universe plus benchmark + vol index.

    Returns {symbol: ohlcv_df}. Tickers that fail to download are skipped with a
    warning rather than aborting the whole pull.
    """
    symbols = [nse_symbol(t) for t in all_tickers()] + [BENCHMARK, VOL_INDEX]
    out: dict[str, pd.DataFrame] = {}
    for symbol in symbols:
        try:
            out[symbol] = fetch_symbol(symbol, start=start, force=force, max_age_hours=max_age_hours)
        except Exception as exc:  # yfinance/network flakiness shouldn't kill the whole pull
            print(f"[data] skipping {symbol}: {exc}")
    return out


if __name__ == "__main__":
    data = fetch_universe()
    print(f"Fetched {len(data)} symbols into {CACHE_DIR}")
