from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def test_topsis_known_example():
    from mgp.mcda import topsis

    # Hwang and Yoon (1981), pp. 130–136, doi:10.1007/978-3-642-48318-9_3.
    # Six criteria and published rounded scores, as reproduced by DecisionMind:
    # https://crisp.decisionmind.app/academy/methods/topsis
    data = pd.read_csv(Path(__file__).parent / "fixtures" / "topsis_hy.csv")
    X = data.iloc[:, 1:-1].to_numpy()
    w = np.array([0.2, 0.1, 0.1, 0.1, 0.2, 0.3])
    benefit = np.array([True, True, True, False, True, True])

    np.testing.assert_allclose(topsis(X, w, benefit), data["published_closeness"], atol=0.001)


def test_vikor_known_example():
    from mgp.mcda import vikor

    # Opricovic and Tzeng (2004), Tables 2–3, doi:10.1016/S0377-2217(03)00020-1.
    X = np.array([[6, 2], [7, 2.75], [10, 3.5]])
    scores = vikor(X, np.array([0.5, 0.5]), np.array([False, True]))

    assert scores.tolist() == pytest.approx([1, 0, 1])


def test_topsis_zero_column(caplog):
    from mgp.mcda import topsis

    X = np.array([[1, 0, 7], [3, 0, 7], [5, 0, 7]])
    scores = topsis(X, np.array([0.1, 0.2, 0.7]), np.array([True, True, False]))

    assert "zero-variance" in caplog.text
    assert scores.tolist() == pytest.approx([0, 0.5, 1])


def test_topsis_transforms_flagged_columns_before_normalisation():
    from mgp.mcda import topsis

    X = np.array([[0, 10], [99, 0], [9, 5]])
    scores = topsis(X, np.array([0.5, 0.5]), np.array([True, True]), skewed=[True, False])

    assert scores.tolist() == pytest.approx([0.5, 0.5, 0.5])
    assert X[1, 0] == 99


def test_saw_weights_oriented_normalised_criteria():
    from mgp.mcda import saw

    X = np.array([[10, 8], [20, 4], [30, 12]])
    scores = saw(X, np.array([0.25, 0.75]), np.array([True, False]))

    assert scores.tolist() == pytest.approx([0.375, 0.875, 0.25])


def test_smaa_reproducible():
    from mgp.mcda import smaa

    X = np.array([[2, 1], [1, 2], [0, 0]])
    benefit = np.array([True, True])
    result = smaa(X, benefit, n=1000, seed=42, top=1)

    pd.testing.assert_frame_equal(result, smaa(X, benefit, n=1000, seed=42, top=1))
    assert result["alt"].tolist() == [0, 1, 2]
    assert result["p_top"].sum() == pytest.approx(1)
    assert result["p_top"].tolist() == pytest.approx([0.5, 0.5, 0], abs=0.06)
    assert result["mean_rank"].tolist() == pytest.approx([1.5, 1.5, 3], abs=0.06)


def test_smaa_splits_ties_at_the_cutoff():
    from mgp.mcda import smaa

    scores = smaa(np.array([[1], [1], [0]]), np.array([True]), n=5, top=1)

    assert scores["p_top"].tolist() == pytest.approx([0.5, 0.5, 0])
    assert scores["mean_rank"].tolist() == pytest.approx([1.5, 1.5, 3])


def test_entropy_equal_columns():
    from mgp.mcda import entropy_weights

    weights = entropy_weights(np.array([[0, 0], [1, 1], [5, 5]]))

    assert weights.tolist() == pytest.approx([0.5, 0.5])


def test_entropy_constant_column_has_no_information():
    from mgp.mcda import entropy_weights

    weights = entropy_weights(np.array([[0, 7, 1], [1, 7, 1], [5, 7, 1]]))

    assert weights.tolist() == pytest.approx([1, 0, 0])


def test_drop_correlated_uses_spearman_in_priority_order():
    from mgp.mcda import drop_correlated

    df = pd.DataFrame({
        "first": [1, 2, 3, 4, 5],
        "curved": [1, 2, 3, 4, 1000],
        "reversed": [5, 4, 3, 2, 1],
        "independent": [5, 1, 3, 2, 4],
    })

    assert drop_correlated(df, ["first", "curved", "reversed", "independent"]) == (
        ["first", "independent"], ["curved", "reversed"],
    )
