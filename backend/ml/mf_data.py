"""Historical NAV pull + local parquet cache, via AMFI (through `mftool`).

Same caching pattern as `data.py`, separate cache dir since scheme codes and
NSE tickers are different key spaces.

Run directly to (re)populate the cache: `python -m ml.mf_data`
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import requests
from mftool import Mftool

from ml.mf_universe import all_scheme_codes

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "historical" / "mf"


@lru_cache
def _mftool() -> Mftool:
    # Constructed lazily: Mftool() hits amfiindia.com on init, which would make
    # even fully-cached reads fail whenever AMFI is unreachable.
    return Mftool()


def _cache_path(scheme_code: int) -> Path:
    return CACHE_DIR / f"{scheme_code}.parquet"


def _fetch_mfapi(scheme_code: int) -> pd.Series:
    # Fallback when amfiindia.com is unreachable: mfapi.in mirrors the same AMFI NAV history.
    data = requests.get(f"https://api.mfapi.in/mf/{scheme_code}", timeout=60).json().get("data") or []
    if not data:
        raise ValueError(f"mfapi returned no data for scheme {scheme_code}")
    return pd.Series(
        [float(row["nav"]) for row in data],
        index=pd.to_datetime([row["date"] for row in data], format="%d-%m-%Y"),
        name="nav",
    )


def fetch_mf_nav(scheme_code: int, force: bool = False) -> pd.Series:
    """Download (or load from cache) daily NAV history for one AMFI scheme code."""
    path = _cache_path(scheme_code)
    if path.exists() and not force:
        return pd.read_parquet(path)["nav"]

    try:
        raw = _mftool().get_scheme_historical_nav(scheme_code, as_Dataframe=True)
        if raw is None or raw.empty:
            raise ValueError(f"mftool returned no data for scheme {scheme_code}")
        nav = raw["nav"].astype(float)
        nav.index = pd.to_datetime(raw.index, format="%d-%m-%Y")
    except Exception:
        nav = _fetch_mfapi(scheme_code)
    nav = nav.sort_index()
    nav.index.name = "date"

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    nav.to_frame("nav").to_parquet(path)
    return nav


def fetch_mf_universe(force: bool = False) -> dict[int, pd.Series]:
    """Fetch NAV history for every scheme in the curated universe.

    Returns {scheme_code: nav_series}. Schemes that fail to download are
    skipped with a warning rather than aborting the whole pull.
    """
    out: dict[int, pd.Series] = {}
    for code in all_scheme_codes():
        try:
            out[code] = fetch_mf_nav(code, force=force)
        except Exception as exc:  # AMFI/network flakiness shouldn't kill the whole pull
            print(f"[mf_data] skipping {code}: {exc}")
    return out


if __name__ == "__main__":
    data = fetch_mf_universe()
    print(f"Fetched {len(data)} schemes into {CACHE_DIR}")
