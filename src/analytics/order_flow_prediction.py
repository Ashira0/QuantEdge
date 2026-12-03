"""Causal features, fixed OLS forecasts, and paired calendar-block inference."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.data_engine.order_flow import BUY, signed_imbalance

from .relative_momentum_stats import draw_folds, interval
from .uncertainty import block_indices

MODELS = {"historical-mean": (), "price-only": ("price",), "flow-only": ("flow",), "combined": ("price", "flow")}


def hourly_grid(frame):
    return frame.set_index("timestamp").asfreq("h")


def causal_features(grid, hours):
    volume = grid[["volume", BUY]].where(grid.feature_eligible.eq(True)).rolling(hours).sum().shift(1)
    imbalance = signed_imbalance(volume[BUY], volume.volume)
    price = np.log(grid.close.shift(1) / grid.open.shift(hours)).where(volume.volume.notna())
    return pd.DataFrame({"price": price, "flow": imbalance}, index=grid.index)


def daily_observations(frame, config):
    grid = hourly_grid(frame)
    features = causal_features(grid, config["feature_hours"])
    delay, horizon = config["execution_delay_hours"], config["forward_hours"]
    entry = grid.open.shift(-delay)
    future = grid.open.shift(-(delay + horizon))
    complete = grid.open.rolling(horizon + 1).count().shift(-(delay + horizon)).eq(horizon + 1)
    features["target"] = (future / entry - 1).where(complete)
    features["label_exit"] = features.index + pd.Timedelta(hours=delay + horizon)
    return features.loc[features.index.hour == config["decision_hour_utc"]]


def design(frame, names):
    return np.column_stack((np.ones(len(frame)), frame[list(names)].to_numpy()))


@dataclass(frozen=True)
class Fitted:
    mean: pd.Series
    scale: pd.Series
    coefficients: dict
    flow_from_price: np.ndarray
    high_residual: float
    last_exit: pd.Timestamp

    def predict(self, sample):
        standardized = (sample[["price", "flow"]] - self.mean) / self.scale
        predictions = {name: design(standardized, features) @ self.coefficients[name] for name, features in MODELS.items()}
        residual = standardized.flow - design(standardized, ("price",)) @ self.flow_from_price
        return sample.assign(**predictions, high_residual=residual.ge(self.high_residual))


def fit(observations, cutoff, quantile):
    train = observations.loc[(observations.index < cutoff) & (observations.label_exit < cutoff)]
    eligible = train.dropna(subset=["price", "flow", "target"])
    mean, scale = eligible[["price", "flow"]].mean(), eligible[["price", "flow"]].std()
    if len(eligible) < 20 or not np.isfinite(scale).all() or scale.le(0).any():
        raise ValueError("Insufficient prior variation to fit the fixed models")
    normalized = (eligible[["price", "flow"]] - mean) / scale
    coefficients = {name: np.linalg.lstsq(design(normalized, columns), eligible.target, rcond=None)[0]
                    for name, columns in MODELS.items()}
    x = design(normalized, ("price",))
    flow_from_price = np.linalg.lstsq(x, normalized.flow, rcond=None)[0]
    high_residual = float(np.quantile(normalized.flow - x @ flow_from_price, quantile))
    return Fitted(mean, scale, coefficients, flow_from_price, high_residual, eligible.label_exit.max()), train


def coefficient_intervals(model, train, bootstrap):
    standardized = (train[["price", "flow"]] - model.mean) / model.scale
    arrays = {name: np.column_stack((design(standardized, features), train.target)) for name, features in MODELS.items()}
    rng = np.random.default_rng(bootstrap["seed"])
    indices = block_indices(rng, "stationary", len(train), bootstrap["primary_length"], bootstrap["draws"])
    for name, features in MODELS.items():
        array = arrays[name]
        draws = np.full((len(indices), len(features) + 1), np.nan)
        for index, sample in enumerate(array[indices]):
            sample = sample[np.isfinite(sample).all(axis=1)]
            if np.linalg.matrix_rank(sample[:, :-1]) == sample.shape[1] - 1:
                draws[index] = np.linalg.lstsq(sample[:, :-1], sample[:, -1], rcond=None)[0]
        for index, feature in enumerate(("intercept", *features)):
            low, high = interval(draws[:, index], .05)
            yield {"model": name, "term": feature, "estimate": model.coefficients[name][index], "lower": low, "upper": high}


def mse_reduction(price, combined, axis=-1):
    denominator = np.nansum(price, axis=axis)
    return np.divide(denominator - np.nansum(combined, axis=axis), denominator,
                     out=np.full(np.shape(denominator), np.nan), where=denominator > 0)


def pooled_intervals(calendar, bootstrap):
    arrays = list(calendar.values())
    combined = np.concatenate(arrays)
    point = mse_reduction(combined[..., 0].ravel(), combined[..., 1].ravel())
    for length in bootstrap["lengths"]:
        rng = np.random.default_rng(bootstrap["seed"])
        pools = draw_folds(rng, arrays, length, bootstrap["draws"])
        estimates = mse_reduction(pools[..., 0].reshape(len(pools), -1), pools[..., 1].reshape(len(pools), -1))
        low, high = interval(estimates, .05)
        yield {"length": length, "estimate": float(point), "lower": low, "upper": high}


def correlations(x, y):
    if x.nunique() < 2 or y.nunique() < 2:
        return np.nan, np.nan
    return x.corr(y), x.rank().corr(y.rank())


def diagnostics(sample):
    target = sample.target
    direction = (target > 0)[target != 0]
    up = direction.mean()
    pearson, spearman = correlations(sample.flow, target)
    signal = {"count": len(sample), "unconditional": target.mean(), "up_frequency": up,
              "majority_direction_accuracy": max(up, 1 - up), "flow_pearson": pearson, "flow_spearman": spearman,
              "positive_flow_mean": target[sample.flow > 0].mean(), "nonpositive_flow_mean": target[sample.flow <= 0].mean(),
              "high_residual_count": int(sample.high_residual.sum()), "high_residual_mean": target[sample.high_residual].mean()}
    signal["high_residual_uplift"] = signal["high_residual_mean"] - signal["unconditional"]
    results = []
    for model in MODELS:
        forecast = sample[model]
        corr, rank = correlations(forecast, target)
        results.append({"model": model, "rmse": np.sqrt(((forecast - target) ** 2).mean()),
                        "mae": (forecast - target).abs().mean(), "pearson": corr, "spearman": rank,
                        "accuracy": forecast.loc[direction.index].gt(0).eq(direction).mean()})
    return signal, results
