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

from ml.features import build_feature_table

from app.ml.train_common import time_based_split, train_risk_model, walk_forward_evaluate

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
WALK_FORWARD_YEARS = list(range(2019, 2027))
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACT_DIR / "risk_model.joblib"
META_PATH = ARTIFACT_DIR / "risk_model_meta.json"


def main():
    table = build_feature_table().dropna(subset=FEATURE_COLUMNS + [TARGET_COLUMN])
    train, test = time_based_split(table, "date", TEST_CUTOFF)
    print(f"train rows: {len(train)}, test rows: {len(test)}")

    model, meta = train_risk_model(train, test, FEATURE_COLUMNS, TARGET_COLUMN, PERSISTENCE_BASELINE_COLUMN)
    meta["test_cutoff"] = TEST_CUTOFF

    print("model   :", meta["model_metrics"])
    print("baseline:", meta["baseline_metrics"])
    improvement = 1 - meta["model_metrics"]["rmse"] / meta["baseline_metrics"]["rmse"]
    print(f"RMSE improvement over naive persistence baseline: {improvement:.1%}")
    print("hyperparameters:", meta["hyperparameters"])

    print("walk-forward (expanding window, yearly test folds):")
    wf = walk_forward_evaluate(table, FEATURE_COLUMNS, TARGET_COLUMN, PERSISTENCE_BASELINE_COLUMN, WALK_FORWARD_YEARS)
    meta["walk_forward"] = wf
    print(f"  mean improvement {wf['mean_improvement']:+.1%} (std {wf['std_improvement']:.1%}), "
          f"beats baseline in {wf['folds_beating_baseline']}/{wf['n_folds']} years")

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    META_PATH.write_text(json.dumps(meta, indent=2))
    print(f"saved model -> {MODEL_PATH}")
    print(f"saved meta  -> {META_PATH}")


if __name__ == "__main__":
    main()
