"""PCA and permutation parallel analysis for State consumption patterns."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA


def state_pca(cons_wide: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Fit PCA on log1p-standardised consumption for eligible States/UTs.

    Scores are indexed by State/UT and correlation loadings by commodity.
    Constant commodities have zero loadings. The caller supplies the eligible
    States/UTs and commodities as the matrix rows and columns.
    """
    consumption = cons_wide.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(consumption).all() or (consumption < 0).any():
        raise ValueError("Consumption must be finite and non-negative")
    if len(consumption) < 2:
        return pd.DataFrame(index=cons_wide.index), pd.DataFrame(index=cons_wide.columns), 0

    logged = np.log1p(consumption)
    varying = np.ptp(logged, axis=0) > 0
    if not varying.any():
        return pd.DataFrame(index=cons_wide.index), pd.DataFrame(index=cons_wide.columns), 0

    values = logged[:, varying]
    standardised = (values - values.mean(axis=0)) / values.std(axis=0, ddof=1)
    n_components = min(len(standardised) - 1, standardised.shape[1])
    pca = PCA(n_components=n_components, svd_solver="full").fit(standardised)

    rng = np.random.default_rng(20261210)
    null_eigenvalues = np.empty((1_000, n_components))
    for i in range(len(null_eigenvalues)):
        permuted = rng.permuted(standardised, axis=0)
        singular_values = np.linalg.svd(permuted, compute_uv=False)
        null_eigenvalues[i] = singular_values[:n_components] ** 2 / (len(permuted) - 1)
    cutoff = np.percentile(null_eigenvalues, 95, axis=0)
    # A component is retained only if all preceding components also pass.
    n_keep = int(np.cumprod(pca.explained_variance_ > cutoff).sum())

    names = [f"PC{i + 1}" for i in range(n_keep)]
    scores = pd.DataFrame(pca.transform(standardised)[:, :n_keep], index=cons_wide.index, columns=names)
    correlations = np.zeros((cons_wide.shape[1], n_keep))
    correlations[varying] = pca.components_[:n_keep].T * np.sqrt(pca.explained_variance_[:n_keep])
    loadings = pd.DataFrame(correlations, index=cons_wide.columns, columns=names)
    return scores, loadings, n_keep
