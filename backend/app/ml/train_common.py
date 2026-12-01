"""Shared training core for risk-tier models -- used by both the stock risk
model (`train.py`) and the mutual fund risk model (`train_mf.py`), so the two
never diverge on methodology (time-based split with embargo, hyperparameters
tuned on a validation period carved out of train, walk-forward evaluation,
tier thresholds derived from train data only, same model family).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import ParameterSampler

# The label is forward vol over the next 21 trading days, so a train row within
# 21 trading days of the cutoff has a label computed from post-cutoff prices.
# Dropping those rows (the "embargo") keeps every train label strictly pre-cutoff.
EMBARGO_DAYS = 21
VALIDATION_DAYS = 252  # last ~12 months of train used to pick hyperparameters

DEFAULT_PARAMS = {"max_depth": 6, "learning_rate": 0.05, "max_iter": 300}
PARAM_SPACE = {
    "max_depth": [3, 4, 5, 6, 8, None],
    "learning_rate": [0.01, 0.02, 0.05, 0.1],
    "max_iter": [100, 200, 300, 500],
    "min_samples_leaf": [20, 50, 100, 200],
    "l2_regularization": [0.0, 0.1, 1.0, 10.0],
}
N_SEARCH_ITER = 20


def time_based_split(
    table: pd.DataFrame, date_col: str, cutoff: str, embargo_days: int = EMBARGO_DAYS
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cutoff_ts = pd.Timestamp(cutoff)
    train = table[table[date_col] < cutoff_ts]
    test = table[table[date_col] >= cutoff_ts]
    if embargo_days:
        train_dates = np.sort(train[date_col].unique())
        if len(train_dates) > embargo_days:
            train = train[train[date_col] < train_dates[-embargo_days]]
    return train, test


def evaluate(y_true, y_pred) -> dict:
    return {
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mae": float(mean_absolute_error(y_true, y_pred)),
    }


def _fit(params: dict, X, y) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(**params, random_state=42).fit(X, y)


def tune_hyperparameters(
    train_df: pd.DataFrame, feature_columns: list[str], target_column: str, date_col: str = "date"
) -> tuple[dict, dict]:
    """Randomized search scored on the last VALIDATION_DAYS of train (with its own
    embargo), so the test period never influences hyperparameter choice."""
    dates = np.sort(train_df[date_col].unique())
    val_start = pd.Timestamp(dates[-VALIDATION_DAYS])
    fit_df, val_df = time_based_split(train_df, date_col, str(val_start.date()))
    X_fit, y_fit = fit_df[feature_columns], fit_df[target_column]
    X_val, y_val = val_df[feature_columns], val_df[target_column]

    candidates = [DEFAULT_PARAMS] + list(ParameterSampler(PARAM_SPACE, N_SEARCH_ITER, random_state=42))
    best_params, best_rmse, default_rmse = None, np.inf, None
    for params in candidates:
        rmse = evaluate(y_val, _fit(params, X_fit, y_fit).predict(X_val))["rmse"]
        if params is DEFAULT_PARAMS:
            default_rmse = rmse
        if rmse < best_rmse:
            best_params, best_rmse = params, rmse
    return best_params, {
        "validation_start": str(val_start.date()),
        "validation_rmse_best": best_rmse,
        "validation_rmse_default": default_rmse,
        "n_candidates": len(candidates),
    }


def train_risk_model(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    baseline_column: str,
) -> tuple[HistGradientBoostingRegressor, dict]:
    params, tuning = tune_hyperparameters(train_df, feature_columns, target_column)

    X_train, y_train = train_df[feature_columns], train_df[target_column]
    X_test, y_test = test_df[feature_columns], test_df[target_column]
    model = _fit(params, X_train, y_train)

    model_metrics = evaluate(y_test, model.predict(X_test))
    baseline_metrics = evaluate(y_test, test_df[baseline_column])

    # Tier thresholds from the TRAIN target distribution only -- using test
    # data here would leak test-set information into the tier boundaries.
    tier_low, tier_high = np.quantile(y_train, [1 / 3, 2 / 3])

    meta = {
        "feature_columns": feature_columns,
        "target_column": target_column,
        "embargo_days": EMBARGO_DAYS,
        "hyperparameters": dict(params),
        "tuning": tuning,
        "tier_thresholds": {"low_max": float(tier_low), "medium_max": float(tier_high)},
        "model_metrics": model_metrics,
        "baseline_metrics": baseline_metrics,
    }
    return model, meta


def walk_forward_evaluate(
    table: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    baseline_column: str,
    test_years: list[int],
    date_col: str = "date",
) -> dict:
    """Expanding-window walk-forward: for each year Y, train (embargoed + tuned)
    on everything before Y and test on Y. Reports per-fold and aggregate RMSE so
    one lucky/unlucky test year can't carry the conclusion."""
    folds = []
    for year in test_years:
        train, test = time_based_split(table, date_col, f"{year}-01-01")
        test = test[test[date_col] < pd.Timestamp(f"{year + 1}-01-01")]
        if test.empty:
            continue
        params, _ = tune_hyperparameters(train, feature_columns, target_column, date_col)
        model = _fit(params, train[feature_columns], train[target_column])
        m = evaluate(test[target_column], model.predict(test[feature_columns]))["rmse"]
        b = evaluate(test[target_column], test[baseline_column])["rmse"]
        folds.append({"test_year": year, "model_rmse": m, "baseline_rmse": b, "improvement": 1 - m / b})
        print(f"  {year}: model {m:.4f}  baseline {b:.4f}  improvement {1 - m / b:+.1%}")

    imp = np.array([f["improvement"] for f in folds])
    return {
        "folds": folds,
        "mean_improvement": float(imp.mean()),
        "std_improvement": float(imp.std(ddof=1)) if len(imp) > 1 else 0.0,
        "folds_beating_baseline": int((imp > 0).sum()),
        "n_folds": len(folds),
    }
