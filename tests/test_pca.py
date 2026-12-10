import numpy as np
import pandas as pd


def test_parallel_analysis_two_factors():
    from mgp.pca import state_pca

    rng = np.random.default_rng(137)
    factors = rng.normal(size=(240, 2))
    values = np.repeat(factors, 3, axis=1) + rng.normal(scale=0.1, size=(240, 6))
    consumption = pd.DataFrame(
        np.exp(values), index=[f"state-{i}" for i in range(240)], columns=list("abcdef")
    )
    consumption["constant"] = 0

    scores, loadings, n_keep = state_pca(consumption)

    assert n_keep == 2
    assert scores.shape == (240, 2)
    assert loadings.shape == (7, 2)
    assert scores.index.equals(consumption.index)
    assert loadings.index.equals(consumption.columns)
    assert scores.columns.equals(loadings.columns)
    assert loadings.loc["constant"].eq(0).all()


def test_state_pca_returns_no_components_for_constant_consumption():
    from mgp.pca import state_pca

    consumption = pd.DataFrame({"a": [0, 0, 0], "b": [2, 2, 2]})

    scores, loadings, n_keep = state_pca(consumption)

    assert n_keep == 0
    assert scores.shape == (3, 0)
    assert loadings.shape == (2, 0)
