"""Feature engineering for mutual fund analysis -- same math as the stock risk
model (`features.py`), applied to NAV series instead of close prices, grouped
by fund category instead of sector. Deliberately reuses `compute_feature_frames`
rather than re-deriving the vol/momentum/beta/peer-corr logic a second time.

Run directly to build and inspect the feature table: `python -m ml.mf_features`
"""

from __future__ import annotations

import pandas as pd

from ml.data import fetch_symbol
from ml.features import SECTOR_CORR_WINDOW, compute_feature_frames
from ml.mf_data import fetch_mf_universe
from ml.mf_universe import CATEGORIES, SCHEME_TO_CATEGORY, all_scheme_codes
from ml.universe import BENCHMARK, VOL_INDEX


def clean_nav_matrix(raw: dict[int, pd.Series]) -> pd.DataFrame:
    """Wide (date x scheme_code) NAV matrix. Columns are scheme codes so they
    line up with CATEGORIES / SCHEME_TO_CATEGORY.
    """
    navs = {code: series for code, series in raw.items() if code in set(all_scheme_codes())}
    prices = pd.concat(navs, axis=1, sort=True).sort_index()
    prices = prices.ffill(limit=2)
    # No blanket dropna(how="any") -- same reasoning as clean_price_matrix in
    # features.py: schemes launched at different times shouldn't cut every
    # other scheme's history down to the youngest fund's start date.
    return prices


def build_mf_feature_table(start: str = "2015-01-01") -> pd.DataFrame:
    raw = fetch_mf_universe()
    prices = clean_nav_matrix(raw)
    prices = prices[prices.index >= pd.Timestamp(start)]

    benchmark_close = fetch_symbol(BENCHMARK, start=start)["Close"]
    benchmark_ret = benchmark_close.pct_change().reindex(prices.index).ffill(limit=2)
    vix_level = fetch_symbol(VOL_INDEX, start=start)["Close"].reindex(prices.index).ffill(limit=2)

    groups = {category: list(schemes.keys()) for category, schemes in CATEGORIES.items()}
    _, feature_frames = compute_feature_frames(prices, benchmark_ret, groups)
    feature_frames[f"category_corr_{SECTOR_CORR_WINDOW}d"] = feature_frames.pop(f"group_corr_{SECTOR_CORR_WINDOW}d")

    wide = pd.concat(feature_frames, axis=1)
    long = wide.stack(level=1, future_stack=True)
    long.index.names = ["date", "scheme_code"]
    long = long.reset_index()

    long["category"] = long["scheme_code"].map(SCHEME_TO_CATEGORY)
    long["india_vix"] = long["date"].map(vix_level)
    long["india_vix_chg_5d"] = long["date"].map(vix_level.pct_change(5))

    return long.sort_values(["scheme_code", "date"]).reset_index(drop=True)


if __name__ == "__main__":
    table = build_mf_feature_table()
    trainable = table.dropna()
    print(f"MF feature table: {len(table):,} rows ({table['scheme_code'].nunique()} schemes, "
          f"{table['date'].min().date()} -> {table['date'].max().date()})")
    print(f"Trainable rows (no NaN in features/target): {len(trainable):,}")
    print(trainable.tail(10).to_string())
