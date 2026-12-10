import pandas as pd
import pytest


def test_tmdi_hand_case():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({"pesticide_key": ["p1"], "crop_key": ["c1"], "limit": [0.5]})
    cons = pd.DataFrame({"domain": ["India"], "crop_key": ["c1"], "g_day": [100]})
    adi = pd.DataFrame({
        "residue_def_key": ["r1"], "pesticide_keys": ["p1"],
        "adi_mg_kg_bw": [0.01], "adi_type": ["numeric"],
    })

    result = tmdi(pairs, cons, adi, 60).iloc[0]

    assert result["residue_def_key"] == "r1"
    assert result["tmdi_mg_kg_bw"] == pytest.approx(0.0008333333)
    assert result["pct_adi"] == pytest.approx(8.333333)


def test_shared_definition_summed_once():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["thiram", "ziram"], "crop_key": ["c1", "c1"],
        "limit": [0.2, 0.4], "limit_source": ["fssai", "none"],
    })
    cons = pd.DataFrame({
        "domain": ["India", "State"], "crop_key": ["c1", "c1"], "g_day": [60, 30],
    })
    adi = pd.DataFrame({
        "residue_def_key": ["shared"], "pesticide_keys": ["thiram;ziram"],
        "adi_mg_kg_bw": [0.01], "adi_type": ["group"],
    })

    result = tmdi(pairs, cons, adi, 60)

    assert result["domain"].tolist() == ["India", "State"]
    assert result["residue_def_key"].tolist() == ["shared", "shared"]
    # The same food is counted once for the definition, at the highest limit.
    assert result["tmdi_mg_kg_bw"].tolist() == pytest.approx([0.0004, 0.0002])
    # Uncovered share is the part that disappears if only covered uses remain.
    assert result["uncovered_share"].tolist() == pytest.approx([0.5, 0.5])


def test_no_adi_not_zero():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["p1", "p2", "p3", "p4", "p5"], "crop_key": ["c1"] * 5,
        "limit": [0.3] * 5,
    })
    cons = pd.DataFrame({"domain": ["India"], "crop_key": ["c1"], "g_day": [60]})
    adi = pd.DataFrame({
        "residue_def_key": ["r1", "r2", "r3", "r4"],
        "pesticide_keys": ["p1", "p2", "p3", "p4"],
        "adi_mg_kg_bw": [None, None, None, 0.0003],
        "adi_type": ["none", "not_specified", "none", "none"],
        "irac_group": [None, None, "1B", None],
    })

    result = tmdi(pairs, cons, adi, 60).set_index("residue_def_key")

    assert result.loc["r1", "pct_adi"] == pytest.approx(20)
    assert result.loc["r1", "adi_type"] == "none"
    assert pd.isna(result.loc["r2", "pct_adi"])
    assert result.loc["r2", "adi_type"] == "not_specified"
    assert result.loc["r3", "pct_adi"] == pytest.approx(100)
    assert result.loc["r4", "pct_adi"] == pytest.approx(100)
    assert result.loc["p5", "pct_adi"] == pytest.approx(20)


def test_tmdi_includes_domains_with_no_diet_data_for_the_crop():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({"pesticide_key": ["p1"], "crop_key": ["c1"], "limit": [0.5]})
    cons = pd.DataFrame({
        "domain": ["India", "State"], "crop_key": ["c1", "c2"], "g_day": [100, 100],
    })
    adi = pd.DataFrame({
        "residue_def_key": ["r1"], "pesticide_keys": [["p1"]],
        "adi_mg_kg_bw": [0.01], "adi_type": ["temporary"],
    })

    result = tmdi(pairs, cons, adi, 60).set_index("domain")

    assert result.loc["State", "tmdi_mg_kg_bw"] == 0
    assert result.loc["State", "pct_adi"] == 0
    assert pd.isna(result.loc["State", "uncovered_share"])
    assert result.loc["State", "adi_type"] == "temporary"


def test_tmdi_leaves_share_missing_when_a_positive_contribution_has_unknown_coverage():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["p1", "p1"], "crop_key": ["c1", "c2"],
        "limit": [0.5, 0.5], "uncovered": [True, pd.NA],
    })
    cons = pd.DataFrame({"domain": ["India", "India"], "crop_key": ["c1", "c2"], "g_day": [60, 60]})
    adi = pd.DataFrame({
        "residue_def_key": ["r1"], "pesticide_keys": ["p1"],
        "adi_mg_kg_bw": [0.01], "adi_type": ["numeric"],
    })

    result = tmdi(pairs, cons, adi, 60).iloc[0]

    assert result["tmdi_mg_kg_bw"] == pytest.approx(0.001)
    assert pd.isna(result["uncovered_share"])


def _one_adi(key="p1"):
    return pd.DataFrame({
        "residue_def_key": ["r1"], "pesticide_keys": [key],
        "adi_mg_kg_bw": [0.01], "adi_type": ["numeric"],
    })


def test_group_pair_does_not_count_member_food_twice():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["p1", "p1"], "crop_key": ["rice", "group:food grains"],
        "limit": [0.5, 0.2],
    })
    cons = pd.DataFrame({
        "domain": ["India"] * 3,
        "crop_key": ["rice", "group:food grains", "group:food grains"],
        "item_code": ["061", "061", "143"], "g_day": [100, 100, 20],
    })

    result = tmdi(pairs, cons, _one_adi(), 60).iloc[0]

    # rice at 0.5 (the higher limit) plus the other grain at the group limit
    assert result["tmdi_mg_kg_bw"] == pytest.approx((0.5 * 100 + 0.2 * 20) / 60000)


def test_shared_basket_is_never_filled_beyond_one():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["p1"] * 3, "crop_key": ["soybean", "cottonseed", "group:oil"],
        "limit": [0.3, 0.1, 0.05],
    })
    cons = pd.DataFrame({
        "domain": ["India"] * 3, "crop_key": ["soybean", "cottonseed", "group:oil"],
        "item_code": ["184"] * 3, "g_day": [60, 60, 60], "share": [0.25, 0.25, 1.0],
    })

    result = tmdi(pairs, cons, _one_adi(), 60).iloc[0]

    # a quarter each at their own limits, the remaining half at the group limit
    assert result["tmdi_mg_kg_bw"] == pytest.approx((0.3 * 15 + 0.1 * 15 + 0.05 * 30) / 60000)


def test_shared_definition_does_not_stack_basket_shares():
    from mgp.intake import tmdi

    pairs = pd.DataFrame({
        "pesticide_key": ["thiram", "ziram"], "crop_key": ["c1", "c1"], "limit": [0.2, 0.4],
    })
    cons = pd.DataFrame({
        "domain": ["India"], "crop_key": ["c1"], "item_code": ["238"],
        "g_day": [60], "share": [0.5],
    })

    result = tmdi(pairs, cons, _one_adi("thiram;ziram"), 60).iloc[0]

    assert result["tmdi_mg_kg_bw"] == pytest.approx(0.4 * 30 / 60000)


@pytest.fixture
def scenario_inputs():
    pairs = pd.DataFrame({
        "pesticide_key": ["p1"] * 5, "crop_key": ["c1", "c2", "c3", "c4", "c5"],
        "mrl_mg_kg": [0.3, None, None, None, None],
        "category": ["registered_with_mrl"] + ["registered_no_mrl"] * 4,
    })
    defaults = pd.DataFrame({
        "pesticide_key": ["p1"] * 4, "crop_key": ["c2", "c3", "c4", "c5"],
        "applicable_limit": [0.02, 0.01, 0.01, 0.01],
    })
    benchmarks = pd.DataFrame({
        "pesticide_key": ["p1"] * 4, "crop_key": ["c1", "c2", "c3", "c4"],
        "s1_limit": [0.5, 0.1, None, 0.01],
        "s1_source": ["codex_commodity", "codex_group", "none", "eu"],
        "eu_loq_flag": [False, False, False, True],
    })
    return pairs, benchmarks, defaults


def test_s0_uses_default(scenario_inputs):
    from mgp.intake import scenario_limits

    result = scenario_limits(*scenario_inputs, scenario="S0_law").set_index("crop_key")

    assert result.loc["c1", "limit"] == pytest.approx(0.3)
    assert result.loc["c2", "limit"] == pytest.approx(0.02)
    assert result.loc["c2", "limit_source"] == "default"


def test_s1_none_keeps_s0(scenario_inputs):
    from mgp.intake import scenario_limits

    result = scenario_limits(*scenario_inputs, scenario="S1_codex_eu").set_index("crop_key")

    assert result["limit"].tolist() == pytest.approx([0.3, 0.1, 0.01, 0.01, 0.01])
    assert result["limit_source"].tolist() == ["fssai", "codex_group", "none", "none", "none"]


def test_s1_missing_nullable_benchmark_keeps_s0(scenario_inputs):
    from mgp.intake import scenario_limits

    pairs, benchmarks, defaults = scenario_inputs
    benchmarks = benchmarks.astype({"s1_limit": "Float64"})
    benchmarks.loc[benchmarks["crop_key"].eq("c3"), "s1_source"] = "codex_group"

    result = scenario_limits(pairs, benchmarks, defaults, "S1_codex_eu").set_index("crop_key")

    assert result.loc["c3", "limit"] == pytest.approx(0.01)
    assert result.loc["c3", "limit_source"] == "none"


def test_s0_reports_missing_default(scenario_inputs):
    from mgp.intake import scenario_limits

    pairs, benchmarks, defaults = scenario_inputs
    with pytest.raises(ValueError, match="c2"):
        scenario_limits(pairs, benchmarks, defaults.iloc[1:], "S0_law")


def test_basis_factor_restates_a_limit_for_the_diet_basis():
    """A polished-rice limit applies to milled grams, so it is 0.66 of itself per paddy gram."""
    from mgp.intake import scenario_limits

    pairs = pd.DataFrame([{"pesticide_key": "x", "crop_key": "rice", "category": "registered_no_mrl",
                           "mrl_mg_kg": None}])
    bench = pd.DataFrame([{"pesticide_key": "x", "crop_key": "rice", "s1_limit": 0.4,
                           "s1_source": "codex_commodity", "basis_factor": 0.66}])
    defaults = pd.DataFrame([{"pesticide_key": "x", "crop_key": "rice", "applicable_limit": 0.01}])
    limits = scenario_limits(pairs, bench, defaults, "S1_codex_eu")
    assert limits["limit"].iloc[0] == pytest.approx(0.264)
