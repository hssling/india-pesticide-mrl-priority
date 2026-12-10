from pathlib import Path
import runpy

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_crop_consumption_applies_aligned_factors_and_keeps_no_diet_as_zero() -> None:
    namespace = runpy.run_path(str(ROOT / "src" / "07_pilot.py"))
    hces = pd.DataFrame(
        [
            {"domain": "state", "State": "01", "state_name": "Example", "item_code": "171", "g_day": 2.0},
            {"domain": "state", "State": "01", "state_name": "Example", "item_code": "172", "g_day": 3.0},
        ]
    )
    crop_map = pd.DataFrame(
        [
            {"crop_key": "sugarcane", "hces_item_codes": "171;172", "raw_factor": "10;20", "status": "grouped"},
            {"crop_key": "specialty", "hces_item_codes": "", "raw_factor": "", "status": "no_diet_data"},
        ]
    )

    result = namespace["build_crop_consumption"](hces, crop_map)

    values = result.groupby("crop_key")["g_day"].sum().to_dict()
    assert values == {"sugarcane": 80.0, "specialty": 0.0}
    # item identity is kept so that intake can count each food once
    items = result[result["crop_key"].eq("sugarcane")].set_index("item_code")["g_day"].to_dict()
    assert items == {"171": 20.0, "172": 60.0}
    assert result["share"].eq(1.0).all()


def test_pilot_counts_no_diet_pairs_not_crops() -> None:
    namespace = runpy.run_path(str(ROOT / "src" / "07_pilot.py"))
    pairs = pd.DataFrame({"crop_key": ["mint", "mint", "rice"]})

    assert namespace["count_no_diet_pairs"](pairs, {"mint"}) == 2


def _basket_inputs():
    hces = pd.DataFrame(
        [{"domain": "all_india", "State": "", "state_name": "All-India", "item_code": code, "g_day": 12.0}
         for code in ("184", "222", "260")]
    )
    rows = [
        ("soybean", "184", "grouped"), ("cottonseed", "184", "grouped"),
        ("watermelon", "222", "mapped"), ("cucurbits", "222", "grouped"),
        ("group:oils", "184", "grouped"), ("sesame", "260", "grouped"),
    ]
    crop_map = pd.DataFrame(
        [{"crop_key": crop, "hces_item_codes": code, "raw_factor": "1", "status": status}
         for crop, code, status in rows]
    )
    return hces, crop_map


@pytest.mark.parametrize(
    ("grouped", "oilseed_share"), [("split", 0.5), ("upper", 1.0), ("zero", 0.0)]
)
def test_shared_baskets_follow_the_grouped_rule(grouped, oilseed_share) -> None:
    from mgp.consumption import build_crop_consumption

    result = build_crop_consumption(*_basket_inputs(), grouped=grouped)

    shares = result.set_index("crop_key")["share"].to_dict()
    assert shares["soybean"] == shares["cottonseed"] == oilseed_share
    # a crop with its own item, a crop-family or group entry, and a lone basket user keep it whole
    assert shares["watermelon"] == shares["cucurbits"] == shares["group:oils"] == shares["sesame"] == 1.0


def test_p90_is_withheld_for_very_small_cells() -> None:
    from mgp.consumption import suppress_small_p90

    cells = pd.DataFrame({"g_day": [1.0, 2.0], "p90_g_day": [5.0, 6.0], "n_hh_consumers": [9, 10]})

    result = suppress_small_p90(cells)

    assert pd.isna(result.loc[0, "p90_g_day"])
    assert result.loc[1, "p90_g_day"] == 6.0
    assert result["g_day"].tolist() == [1.0, 2.0]
