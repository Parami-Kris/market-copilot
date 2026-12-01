"""Live risk inference for a single ticker, reusing the training feature
pipeline (`ml.features`) so live predictions can't silently drift from what
the model was actually trained on.
"""

import json
import logging
import threading
import time
from functools import lru_cache

import joblib
import pandas as pd
from ml.features import build_feature_table
from ml.universe import all_tickers

from app.ml.train import FEATURE_COLUMNS, META_PATH, MODEL_PATH

log = logging.getLogger(__name__)


@lru_cache
def load_model():
    return joblib.load(MODEL_PATH)


@lru_cache
def load_meta() -> dict:
    return json.loads(META_PATH.read_text())


def resolve_ticker(raw_ticker: str) -> str | None:
    universe = {t.upper() for t in all_tickers()}
    candidate = raw_ticker.upper()
    return candidate if candidate in universe else None


# Rebuilding the full-universe feature table re-downloads ~50 symbols, far
# too slow to do inside a (voice) request. Stale-while-revalidate: serve the
# table already built and refresh it in a background thread once it ages out.
PRICE_MAX_AGE_HOURS = 6
_table: pd.DataFrame | None = None
_table_built_at = 0.0
_refreshing = False
_table_lock = threading.Lock()


def _build_table() -> pd.DataFrame:
    return build_feature_table(max_age_hours=PRICE_MAX_AGE_HOURS).dropna(subset=FEATURE_COLUMNS)


def refresh_features_table() -> None:
    global _table, _table_built_at, _refreshing
    try:
        table = _build_table()
        with _table_lock:
            _table, _table_built_at = table, time.time()
    except Exception:
        log.exception("feature table refresh failed; keeping the previous table")
    finally:
        _refreshing = False


def _latest_features_table() -> pd.DataFrame:
    global _refreshing
    if _table is None:
        refresh_features_table()
        if _table is None:
            raise RuntimeError("risk model features are unavailable right now")
    elif time.time() - _table_built_at > PRICE_MAX_AGE_HOURS * 3600 and not _refreshing:
        _refreshing = True
        threading.Thread(target=refresh_features_table, daemon=True).start()
    return _table


def get_latest_features(ticker: str) -> dict:
    table = _latest_features_table()
    rows = table[table["ticker"] == ticker]
    if rows.empty:
        raise ValueError(f"no feature data available for {ticker}")
    return rows.sort_values("date").iloc[-1].to_dict()


def tier_for(predicted_vol: float, thresholds: dict) -> str:
    if predicted_vol <= thresholds["low_max"]:
        return "Low"
    if predicted_vol <= thresholds["medium_max"]:
        return "Medium"
    return "High"


def predict_risk(ticker: str) -> dict:
    features = get_latest_features(ticker)
    model = load_model()
    meta = load_meta()

    row = pd.DataFrame([{col: features[col] for col in meta["feature_columns"]}])
    predicted_vol = float(model.predict(row)[0])
    tier = tier_for(predicted_vol, meta["tier_thresholds"])

    return {
        "ticker": ticker,
        "as_of": str(pd.Timestamp(features["date"]).date()),
        "sector": features["sector"],
        "predicted_fwd_vol_21d": predicted_vol,
        "risk_tier": tier,
        "current_vol_21d": features["vol_21d"],
        "current_vol_63d": features["vol_63d"],
        "beta_126d": features["beta_126d"],
        "sector_corr_63d": features["sector_corr_63d"],
        "india_vix": features["india_vix"],
    }
