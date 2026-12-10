"""Multi-criteria scoring and weight sensitivity for the prioritisation."""

import logging

import numpy as np
import pandas as pd

_LOGGER = logging.getLogger(__name__)


def topsis(
    X: np.ndarray, w: np.ndarray, benefit: np.ndarray, *, skewed: np.ndarray | None = None,
) -> np.ndarray:
    """Return TOPSIS closeness, with larger values preferred."""
    X = _matrix(X)
    weights = _weights(w, X.shape[1])
    retained, ideal, anti_ideal = _topsis_distances(X, benefit, skewed)
    return _closeness(ideal, anti_ideal, weights[retained])


def vikor(X: np.ndarray, w: np.ndarray, benefit: np.ndarray, v: float = 0.5) -> np.ndarray:
    """Return the VIKOR compromise index Q, with smaller values preferred."""
    if not 0 <= v <= 1:
        raise ValueError("v must be between 0 and 1")
    X = _matrix(X)
    losses = _normalised_losses(X, benefit) * _weights(w, X.shape[1])
    group_loss = losses.sum(axis=1)
    regret = losses.max(axis=1)
    return v * _relative_loss(group_loss) + (1 - v) * _relative_loss(regret)


def saw(X: np.ndarray, w: np.ndarray, benefit: np.ndarray) -> np.ndarray:
    """Return simple additive scores on benefit-oriented min–max scales."""
    X = _matrix(X)
    return (1 - _normalised_losses(X, benefit)) @ _weights(w, X.shape[1])


def entropy_weights(X: np.ndarray) -> np.ndarray:
    """Return Shannon entropy weights, or uniform weights if all columns are constant."""
    X = _matrix(X)
    uniform = np.full(X.shape[1], 1 / X.shape[1])
    varying = np.ptp(X, axis=0) > 0
    if not varying.any():
        return uniform

    # Shift only signed criteria so that the column shares are nonnegative.
    values = X[:, varying] - np.minimum(X[:, varying].min(axis=0), 0)
    shares = values / values.sum(axis=0)
    log_shares = np.log(shares, out=np.zeros_like(shares), where=shares > 0)
    diversity = np.zeros(X.shape[1])
    diversity[varying] = np.maximum(1 + (shares * log_shares).sum(axis=0) / np.log(len(X)), 0)
    total = diversity.sum()
    return diversity / total if total else uniform


def smaa(
    X: np.ndarray, benefit: np.ndarray, n: int = 10000, seed: int = 20261210, top: int = 20,
    *, skewed: np.ndarray | None = None,
) -> pd.DataFrame:
    """Estimate TOPSIS rank acceptability across flat Dirichlet weight draws.

    Alternatives are numbered from zero. Tied scores share mean rank and
    split any available places at the top-rank cutoff.
    """
    if n < 1 or top < 0:
        raise ValueError("n must be positive and top must be nonnegative")
    X = _matrix(X)
    retained, ideal, anti_ideal = _topsis_distances(X, benefit, skewed)
    rng = np.random.default_rng(seed)
    n_criteria = retained.sum()
    weights = rng.dirichlet(np.ones(n_criteria), size=n) if n_criteria else np.empty((n, 0))
    top_hits = np.zeros(len(X))
    rank_total = np.zeros(len(X))

    for w in weights:
        scores = _closeness(ideal, anti_ideal, w)
        _, groups, group_sizes = np.unique(-scores, return_inverse=True, return_counts=True)
        group_starts = group_sizes.cumsum() - group_sizes
        ranks = group_starts + (group_sizes + 1) / 2
        accepted = np.clip(top - group_starts, 0, group_sizes) / group_sizes
        rank_total += ranks[groups]
        top_hits += accepted[groups]

    return pd.DataFrame({"alt": np.arange(len(X)), "p_top": top_hits / n, "mean_rank": rank_total / n})


def drop_correlated(
    df: pd.DataFrame, order: list[str], thr: float = 0.8,
) -> tuple[list[str], list[str]]:
    """Retain criteria in priority order, screening by absolute Spearman rho."""
    correlations = df[order].corr(method="spearman").abs()
    kept, dropped = [], []
    for column in order:
        if correlations.loc[column, kept].gt(thr).any():
            dropped.append(column)
        else:
            kept.append(column)
    return kept, dropped


def _matrix(X: np.ndarray) -> np.ndarray:
    matrix = np.asarray(X, dtype=float)
    if matrix.ndim != 2 or not all(matrix.shape) or not np.isfinite(matrix).all():
        raise ValueError("X must be a nonempty 2D matrix of finite values")
    return matrix


def _weights(w: np.ndarray, columns: int) -> np.ndarray:
    weights = np.asarray(w, dtype=float)
    if (
        weights.shape != (columns,) or not np.isfinite(weights).all()
        or (weights < 0).any() or not (weights > 0).any()
    ):
        raise ValueError("w must contain one finite, nonnegative weight per criterion and a positive total")
    scaled = weights / weights.max()
    return scaled / scaled.sum()


def _criterion_mask(mask: np.ndarray, columns: int, name: str) -> np.ndarray:
    flags = np.asarray(mask, dtype=bool)
    if flags.shape != (columns,):
        raise ValueError(f"{name} must contain one flag per criterion")
    return flags


def _topsis_distances(
    X: np.ndarray, benefit: np.ndarray, skewed: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    maximise = _criterion_mask(benefit, X.shape[1], "benefit")
    if skewed is not None:
        flags = _criterion_mask(skewed, X.shape[1], "skewed")
        if (X[:, flags] <= -1).any():
            raise ValueError("Log-transformed criteria must be greater than -1")
        X = X.copy()
        X[:, flags] = np.log1p(X[:, flags]) / np.log(10)

    retained = (X != X[0]).any(axis=0)
    if not retained.all():
        _LOGGER.warning("Dropped zero-variance TOPSIS columns %s", np.flatnonzero(~retained).tolist())
    values = X[:, retained]
    scaled = values / np.abs(values).max(axis=0)
    normalised = scaled / np.linalg.norm(scaled, axis=0)
    low, high = normalised.min(axis=0), normalised.max(axis=0)
    best = np.where(maximise[retained], high, low)
    worst = np.where(maximise[retained], low, high)
    return retained, (normalised - best) ** 2, (normalised - worst) ** 2


def _closeness(ideal: np.ndarray, anti_ideal: np.ndarray, weights: np.ndarray) -> np.ndarray:
    squared_weights = weights ** 2
    distance_best = np.sqrt(ideal @ squared_weights)
    distance_worst = np.sqrt(anti_ideal @ squared_weights)
    total_distance = distance_best + distance_worst
    return np.divide(
        distance_worst, total_distance,
        out=np.full_like(total_distance, 0.5), where=total_distance > 0,
    )


def _relative_loss(values: np.ndarray) -> np.ndarray:
    gaps = values - values.min(axis=0)
    span = gaps.max(axis=0)
    return np.divide(gaps, span, out=np.zeros_like(gaps), where=span > 0)


def _normalised_losses(X: np.ndarray, benefit: np.ndarray) -> np.ndarray:
    maximise = _criterion_mask(benefit, X.shape[1], "benefit")
    return _relative_loss(np.where(maximise, -X, X))
