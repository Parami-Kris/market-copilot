"""Train the risk-scoring model and back-test it against a naive baseline.

Usage: run as a script from `backend/` with the venv active:
    python -m app.ml.train

Time-based split: everything before `TEST_CUTOFF` is train, everything on/
after it is test — never a random shuffle, since a random split would leak
future volatility regimes into training via overlapping rolling windows.

Feature engineering lives in `ml.features` (top-level `backend/ml/` package,
not this one) — that module was built independently and turned out to have
a better sector taxonomy and more resilient data pull than the first version
of this file did, so this trains on top of it instead of duplicating it.
"""

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

from ml.features import build_feature_table

FEATURE_COLUMNS = [
    "vol_21d",
    "vol_63d",
    "mom_21d",
    "mom_63d",
    "beta_126d",
    "sector_corr_63d",
    "india_vix",
    "india_vix_chg_5d",
]
TARGET_COLUMN = "target_fwd_vol_21d"
PERSISTENCE_BASELINE_COLUMN = "vol_21d"

TEST_CUTOFF = "2025-07-08"  # last ~12 months held out
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACT_DIR / "risk_model.joblib"
META_PATH = ARTIFACT_DIR / "risk_model_meta.json"


def time_based_split(table: pd.DataFrame, cutoff: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    cutoff_ts = pd.Timestamp(cutoff)
    return table[table["date"] < cutoff_ts], table[table["date"] >= cutoff_ts]


def evaluate(y_true, y_pred) -> dict:
    return {
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mae": float(mean_absolute_error(y_true, y_pred)),
    }


def main():
    table = build_feature_table().dropna(subset=FEATURE_COLUMNS + [TARGET_COLUMN])
    train, test = time_based_split(table, TEST_CUTOFF)
    print(f"train rows: {len(train)}, test rows: {len(test)}")

    X_train, y_train = train[FEATURE_COLUMNS], train[TARGET_COLUMN]
    X_test, y_test = test[FEATURE_COLUMNS], test[TARGET_COLUMN]

    model = HistGradientBoostingRegressor(
        max_depth=6,
        learning_rate=0.05,
        max_iter=300,
        random_state=42,
    )
    model.fit(X_train, y_train)

    model_metrics = evaluate(y_test, model.predict(X_test))
    baseline_metrics = evaluate(y_test, test[PERSISTENCE_BASELINE_COLUMN])

    print("model   :", model_metrics)
    print("baseline:", baseline_metrics)
    improvement = 1 - model_metrics["rmse"] / baseline_metrics["rmse"]
    print(f"RMSE improvement over naive persistence baseline: {improvement:.1%}")

    # Tier thresholds from the TRAIN target distribution only — using test
    # data here would leak test-set information into the tier boundaries.
    tier_low, tier_high = np.quantile(y_train, [1 / 3, 2 / 3])

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    META_PATH.write_text(
        json.dumps(
            {
                "feature_columns": FEATURE_COLUMNS,
                "target_column": TARGET_COLUMN,
                "test_cutoff": TEST_CUTOFF,
                "tier_thresholds": {"low_max": float(tier_low), "medium_max": float(tier_high)},
                "model_metrics": model_metrics,
                "baseline_metrics": baseline_metrics,
            },
            indent=2,
        )
    )
    print(f"saved model -> {MODEL_PATH}")
    print(f"saved meta  -> {META_PATH}")


if __name__ == "__main__":
    main()
