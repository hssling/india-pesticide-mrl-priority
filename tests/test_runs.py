import pandas as pd
import pytest


def test_reach_counts_states_where_crop_is_in_the_top_fifth():
    from mgp.runs import state_reach

    crops = [f"c{i}" for i in range(1, 11)]
    rows = [("state:01", crop, grams) for crop, grams in zip(crops, range(1, 11))]
    rows += [("state:02", crop, grams) for crop, grams in zip(crops, range(10, 0, -1))]
    rows += [("state:01", "group:x", 100), ("state:02", "group:x", 0), ("national", "c10", 999)]
    totals = pd.DataFrame(rows, columns=["domain", "crop_key", "g_day"])

    reach = state_reach(totals, crops)

    # top fifth of ten crops = the two largest in each State; the family entry
    # does not set the bar but is counted against it
    assert reach["c10"] == 1 and reach["c9"] == 1 and reach["c1"] == 1 and reach["c2"] == 1
    assert reach["c5"] == 0
    assert reach["group:x"] == 1


def test_eu_first_takes_the_lowest_eu_value_within_a_definition():
    from mgp.runs import eu_first_adi

    adi = pd.DataFrame({
        "residue_def_key": ["g", "p", "q"], "pesticide_keys": ["a;b", "p", "q"],
        "adi_mg_kg_bw": [0.03, 0.1, 0.2], "adi_type": ["group", "numeric", "numeric"],
        "adi_source": ["jmpr"] * 3,
    })
    eu = pd.DataFrame({
        "pesticide_keys": ["a", "b", "p"], "adi_mg_kg_bw": [0.05, 0.007, None],
        "adi_type": ["numeric", "numeric", "none"],
    })

    result = eu_first_adi(adi, eu).set_index("residue_def_key")

    assert result.loc["g", "adi_mg_kg_bw"] == 0.007 and result.loc["g", "adi_source"] == "eu"
    assert result.loc["p", "adi_mg_kg_bw"] == 0.1 and result.loc["p", "adi_source"] == "jmpr"
    assert result.loc["q", "adi_mg_kg_bw"] == 0.2


def test_fill_uses_the_highest_indian_limit_only_where_there_is_no_benchmark():
    from mgp.runs import fill_max_fssai

    limits = pd.DataFrame({
        "pesticide_key": ["p", "p", "p"], "crop_key": ["a", "b", "c"],
        "limit": [0.01, 0.3, 0.01], "limit_source": ["none", "codex_group", "none"],
    })
    census = pd.DataFrame({"pesticide_key": ["p", "p", "q"], "mrl_mg_kg": ["0.5", "2", "9"]})

    result = fill_max_fssai(limits, census)

    assert result["limit"].tolist() == [2.0, 0.3, 2.0]


def test_milled_rice_drops_the_paddy_factor_everywhere():
    from mgp.runs import milled_rice_map

    crop_map = pd.DataFrame({
        "crop_key": ["rice", "group:food grains"],
        "hces_item_codes": ["061;102", "061;145"], "raw_factor": ["1.5;1.5", "1.5;1"],
    })

    result = milled_rice_map(crop_map)

    assert result["raw_factor"].tolist() == ["1;1", "1;1"]


def test_p90_run_falls_back_to_the_mean_when_withheld():
    from mgp.runs import p90_means

    hces = pd.DataFrame({"g_day": ["2", "3"], "p90_g_day": ["8", ""]})

    assert p90_means(hces)["g_day"].tolist() == [8.0, 3.0]


def test_no_diet_crops_take_the_median_of_their_codex_group():
    from mgp.runs import impute_no_diet

    cons = pd.DataFrame({
        "domain": ["national"] * 4, "crop_key": ["a", "b", "c", "z"],
        "item_code": ["1", "2", "3", ""], "g_day": [10.0, 40.0, 20.0, 0.0],
        "share": [1.0, 0.5, 1.0, 1.0],
    })
    crop_map = pd.DataFrame({
        "crop_key": ["a", "b", "c", "z"], "status": ["mapped"] * 3 + ["no_diet_data"],
    })
    groups = {"a": "herbs", "b": "herbs", "c": "herbs", "z": "herbs"}

    result = impute_no_diet(cons, crop_map, groups)

    z = result[result["crop_key"].eq("z")]
    assert len(z) == 1 and z["g_day"].iloc[0] == pytest.approx(20.0)
