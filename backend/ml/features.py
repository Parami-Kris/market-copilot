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


def clean_price_matrix(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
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


def _group_corr(
    returns: pd.DataFrame, benchmark_ret: pd.Series, groups: dict[str, list[str]], window: int
) -> pd.DataFrame:
    """Rolling correlation of each column's returns with its (self-excluded) peer group.

    Groups with only one member fall back to correlation with the benchmark index,
    since an excluded-self peer average is undefined for n=1. Generic over what the
    grouping represents -- stock sector, mutual fund category, etc.
    """
    out = pd.DataFrame(index=returns.index, columns=returns.columns, dtype=float)
    for _group_name, members in groups.items():
        members = [m for m in members if m in returns.columns]
        if len(members) < 2:
            for member in members:
                out[member] = returns[member].rolling(window).corr(benchmark_ret)
            continue
        # peer_sum via a plain .sum(axis=1) skips NaN by default, which would
        # silently understate the average on dates where a member has no data yet
        # (e.g. a stock pre-IPO, a fund pre-launch) while still dividing by the
        # full member count -- restricting to dates where every member has data
        # keeps the average (and the constant denominator below) correct.
        complete = returns[members].dropna(how="any")
        peer_sum = complete.sum(axis=1)
        for member in members:
            peer_avg = (peer_sum - complete[member]) / (len(members) - 1)
            peer_avg = peer_avg.reindex(returns.index)
            out[member] = returns[member].rolling(window).corr(peer_avg)
    return out


def compute_feature_frames(
    prices: pd.DataFrame,
    benchmark_ret: pd.Series,
    groups: dict[str, list[str]],
    vol_windows: tuple[int, ...] = VOL_WINDOWS,
    mom_windows: tuple[int, ...] = MOMENTUM_WINDOWS,
    beta_window: int = BETA_WINDOW,
    corr_window: int = SECTOR_CORR_WINDOW,
    target_horizon: int = TARGET_HORIZON,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Shared feature math (vol, momentum, beta, peer-group correlation, forward-vol
    target) for any wide (date x id) price/NAV matrix. Used for both the stock risk
    model and the mutual fund analysis, so the two never drift apart.
    """
    returns = prices.pct_change()

    feature_frames: dict[str, pd.DataFrame] = {}
    for w in vol_windows:
        feature_frames[f"vol_{w}d"] = returns.rolling(w).std() * np.sqrt(TRADING_DAYS_PER_YEAR)
    for w in mom_windows:
        feature_frames[f"mom_{w}d"] = prices.pct_change(w)

    cov = returns.rolling(beta_window).cov(benchmark_ret)
    var_bm = benchmark_ret.rolling(beta_window).var()
    feature_frames[f"beta_{beta_window}d"] = cov.div(var_bm, axis=0)

    feature_frames[f"group_corr_{corr_window}d"] = _group_corr(returns, benchmark_ret, groups, corr_window)

    # Forward realized volatility over the next target_horizon trading days -- the label.
    feature_frames["target_fwd_vol_21d"] = (
        returns.rolling(target_horizon).std().shift(-target_horizon) * np.sqrt(TRADING_DAYS_PER_YEAR)
    )
    return returns, feature_frames


def build_feature_table(start: str = "2015-01-01", max_age_hours: float | None = None) -> pd.DataFrame:
    raw = fetch_universe(start=start, max_age_hours=max_age_hours)
    prices = clean_price_matrix(raw)

    benchmark_ret = raw[BENCHMARK]["Close"].pct_change().reindex(prices.index).ffill(limit=2)
    vix_level = raw[VOL_INDEX]["Close"].reindex(prices.index).ffill(limit=2)

    _, feature_frames = compute_feature_frames(prices, benchmark_ret, SECTORS)
    feature_frames[f"sector_corr_{SECTOR_CORR_WINDOW}d"] = feature_frames.pop(f"group_corr_{SECTOR_CORR_WINDOW}d")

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
