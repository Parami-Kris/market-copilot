"""Feature engineering for the risk-scoring model.

All features at row date t are computed from rolling windows ending at t (backward
-looking only). The target is intentionally forward-looking -- that's the label we're
trying to predict, not a feature -- and is undefined (NaN) for the most recent ~21
trading days of each ticker until enough future data exists.

Run directly to build and inspect the feature table: `python -m ml.features`
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.data import fetch_universe
from ml.universe import BENCHMARK, SECTORS, TICKER_TO_SECTOR, VOL_INDEX, all_tickers, nse_symbol

TRADING_DAYS_PER_YEAR = 252
VOL_WINDOWS = (21, 63)
MOMENTUM_WINDOWS = (21, 63)
BETA_WINDOW = 126
SECTOR_CORR_WINDOW = 63
TARGET_HORIZON = 21


def _clean_price_matrix(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Wide (date x ticker) close-price matrix for the stock universe only.

    Columns are bare tickers (no .NS suffix) so they line up with SECTORS /
    TICKER_TO_SECTOR, which are keyed on the bare ticker.
    """
    symbol_to_ticker = {nse_symbol(t): t for t in all_tickers()}
    closes = {
        symbol_to_ticker[symbol]: df["Close"]
        for symbol, df in raw.items()
        if symbol in symbol_to_ticker
    }
    prices = pd.concat(closes, axis=1).sort_index()
    prices = prices.ffill(limit=2)
    # NOT dropna(how="any") here: HDFCLIFE/SBILIFE both IPO'd in late 2017,
    # so a blanket cross-sectional dropna silently cut ~3 years of history
    # for every OTHER ticker too, just because two columns were empty before
    # they existed. Each ticker's own NaN-before-listing stays scoped to its
    # own column; rolling ops downstream already handle that per-column.
    return prices


def _sector_corr(returns: pd.DataFrame, benchmark_ret: pd.Series) -> pd.DataFrame:
    """Rolling correlation of each ticker's returns with its (self-excluded) sector peers.

    Sectors with only one member fall back to correlation with the benchmark index,
    since an excluded-self peer average is undefined for n=1.
    """
    out = pd.DataFrame(index=returns.index, columns=returns.columns, dtype=float)
    for sector, members in SECTORS.items():
        members = [m for m in members if m in returns.columns]
        if len(members) < 2:
            for ticker in members:
                out[ticker] = returns[ticker].rolling(SECTOR_CORR_WINDOW).corr(benchmark_ret)
            continue
        # sector_sum via a plain .sum(axis=1) skips NaN by default, which
        # would silently understate the average on dates where a member
        # hasn't listed yet (e.g. HDFCLIFE/SBILIFE pre-2017) while still
        # dividing by the full member count — restricting to dates where
        # every member has data keeps the average (and the constant
        # denominator below) correct.
        complete = returns[members].dropna(how="any")
        sector_sum = complete.sum(axis=1)
        for ticker in members:
            peer_avg = (sector_sum - complete[ticker]) / (len(members) - 1)
            peer_avg = peer_avg.reindex(returns.index)
            out[ticker] = returns[ticker].rolling(SECTOR_CORR_WINDOW).corr(peer_avg)
    return out


def build_feature_table(start: str = "2015-01-01") -> pd.DataFrame:
    raw = fetch_universe(start=start)
    prices = _clean_price_matrix(raw)
    returns = prices.pct_change()

    benchmark_ret = raw[BENCHMARK]["Close"].pct_change().reindex(returns.index).ffill(limit=2)
    vix_level = raw[VOL_INDEX]["Close"].reindex(returns.index).ffill(limit=2)

    feature_frames: dict[str, pd.DataFrame] = {}
    for w in VOL_WINDOWS:
        feature_frames[f"vol_{w}d"] = returns.rolling(w).std() * np.sqrt(TRADING_DAYS_PER_YEAR)
    for w in MOMENTUM_WINDOWS:
        feature_frames[f"mom_{w}d"] = prices.pct_change(w)

    cov = returns.rolling(BETA_WINDOW).cov(benchmark_ret)
    var_bm = benchmark_ret.rolling(BETA_WINDOW).var()
    feature_frames[f"beta_{BETA_WINDOW}d"] = cov.div(var_bm, axis=0)

    feature_frames[f"sector_corr_{SECTOR_CORR_WINDOW}d"] = _sector_corr(returns, benchmark_ret)

    # Forward realized volatility over the next TARGET_HORIZON trading days -- the label.
    feature_frames["target_fwd_vol_21d"] = (
        returns.rolling(TARGET_HORIZON).std().shift(-TARGET_HORIZON) * np.sqrt(TRADING_DAYS_PER_YEAR)
    )

    wide = pd.concat(feature_frames, axis=1)
    long = wide.stack(level=1, future_stack=True)
    long.index.names = ["date", "ticker"]
    long = long.reset_index()

    long["sector"] = long["ticker"].map(TICKER_TO_SECTOR)
    long["india_vix"] = long["date"].map(vix_level)
    long["india_vix_chg_5d"] = long["date"].map(vix_level.pct_change(5))

    return long.sort_values(["ticker", "date"]).reset_index(drop=True)


if __name__ == "__main__":
    table = build_feature_table()
    trainable = table.dropna()
    print(f"Feature table: {len(table):,} rows ({table['ticker'].nunique()} tickers, "
          f"{table['date'].min().date()} -> {table['date'].max().date()})")
    print(f"Trainable rows (no NaN in features/target): {len(trainable):,}")
    print(trainable.tail(10).to_string())
