from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_breadth_covers_every_uncovered_pair():
    census = pd.read_csv(ROOT / "data" / "study24" / "outputs" / "census_pairs.csv", dtype=str)
    breadth = pd.read_csv(ROOT / "data" / "registration_breadth.csv")
    uncovered = census.loc[census["category"].eq("registered_no_mrl"), ["pesticide_key", "crop_key"]]
    merged = uncovered.merge(breadth, how="left", on=["pesticide_key", "crop_key"], validate="one_to_one")
    assert len(merged) == 915 and merged["n_products"].ge(1).all()


def test_pair_contribution_uses_attributable_grams_and_flags_no_adi():
    from mgp.priority import pair_contribution

    limits = pd.DataFrame({"pesticide_key": ["p", "q"], "crop_key": ["c", "c"], "limit": [0.5, 0.5]})
    cons = pd.DataFrame({"domain": ["national", "national", "state:01"], "crop_key": ["c", "c", "c"],
                         "item_code": ["1", "2", "1"], "g_day": [100.0, 20.0, 999.0], "share": [0.5, 1.0, 1.0]})
    adi = pd.DataFrame({"pesticide_keys": ["p", "q"], "adi_mg_kg_bw": [0.01, None],
                        "adi_type": ["numeric", "not_specified"]})

    result = pair_contribution(limits, cons, adi, 60).set_index("pesticide_key")

    assert result.loc["p", "pct_adi"] == pytest.approx(100 * 0.5 * 70 / 1000 / 60 / 0.01)
    assert result.loc["q", "pct_adi"] == 0 and bool(result.loc["q", "low_concern"])
    assert not result.loc["p", "low_concern"]


def test_only_skewed_criteria_are_marked_for_log_transform():
    from mgp.priority import skewed_criteria

    X = np.array([[1, 1], [2, 1], [3, 1], [4, 1], [5, 1], [6, 100]], dtype=float)

    assert skewed_criteria(X).tolist() == [False, True]


def test_action_matrix_crosses_top_fifth_with_benchmark():
    from mgp.priority import action_matrix

    ranked = pd.DataFrame({"score": [0.9, 0.8, 0.3, 0.2, 0.1], "s1_source": ["eu", "none", "codex_group", "none", "none"]})

    result = action_matrix(ranked)

    assert result["high_priority"].tolist() == [True, False, False, False, False]
    assert result["quadrant"].tolist()[:3] == ["quick win", "lower priority, no benchmark",
                                             "lower priority, benchmark available"]


def test_pca_columns_merge_crops_that_share_the_same_survey_items():
    from mgp.priority import state_matrix

    cons = pd.DataFrame({
        "domain": ["state:01"] * 3 + ["state:02"] * 3,
        "crop_key": ["ber", "plum", "rice"] * 2, "item_code": ["238", "238", "061"] * 2,
        "g_day": [1.0, 1.0, 100.0, 3.0, 3.0, 50.0], "share": [0.5, 0.5, 1.0] * 2,
    })

    matrix = state_matrix(cons, ["ber", "plum", "rice"])

    assert sorted(matrix.columns) == ["ber + plum", "rice"]
    assert matrix.loc["state:01", "ber + plum"] == 1.0
