"""Live risk inference for a single ticker, reusing the training feature
pipeline (`ml.features`) so live predictions can't silently drift from what
the model was actually trained on.
"""

import json
from functools import lru_cache

import joblib
import pandas as pd
from ml.features import build_feature_table
from ml.universe import all_tickers

from app.ml.train import FEATURE_COLUMNS, META_PATH, MODEL_PATH


@lru_cache
def _load_model():
    return joblib.load(MODEL_PATH)


@lru_cache
def _load_meta() -> dict:
    return json.loads(META_PATH.read_text())


def resolve_ticker(raw_ticker: str) -> str | None:
    universe = {t.upper() for t in all_tickers()}
    candidate = raw_ticker.upper()
    return candidate if candidate in universe else None


@lru_cache
def _latest_features_table() -> pd.DataFrame:
    # Rebuilding the full-universe feature table costs the same as training-
    # data prep — cached per process so repeated requests don't redo it.
    return build_feature_table().dropna(subset=FEATURE_COLUMNS)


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
    model = _load_model()
    meta = _load_meta()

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
