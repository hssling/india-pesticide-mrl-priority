from pathlib import Path
import runpy

import pandas as pd
import pytest

from mgp import hces


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data_raw" / "sources"
HCES_ZIP = ROOT.parents[1] / "data_local" / "hces2023_24" / "HCES_Data_2023-24_Csv.zip"
ITEMS_CSV = ROOT / "data" / "hces_items.csv"


@pytest.fixture
def households():
    return pd.DataFrame({
        "FSU_Serial_No": ["00100", "00101"],
        "Second_Stage_Stratum_No": ["1", "1"],
        "Sample_Household_No": ["01", "01"],
        "State": ["29", "29"],
        "Sector": ["1", "1"],
        "HH_Size_FDQ": [4, 2],
        "Multiplier": [20000, 10000],
    })


def food_for_a(households, quantities):
    hh = households.drop(columns="HH_Size_FDQ").iloc[0].to_dict()
    return pd.DataFrame([
        {**hh, "Item_Code": code, "Total_Consumption_Quantity": quantity}
        for code, quantity in quantities.items()
    ])


def test_ratio_estimator_hand_case(households):
    items = hces.load_items(ITEMS_CSV).query("item_code == '202'")
    result = hces.per_capita_g_day(food_for_a(households, {"202": 2}), households, items, [])
    assert list(result.columns) == ["item_code", "g_day", "n_hh"]
    assert result.loc[0, "g_day"] == pytest.approx(57.142857)


def test_denominator_all_households(households):
    items = hces.load_items(ITEMS_CSV).query("item_code == '202'")
    food = food_for_a(households, {"202": 2})
    result = hces.per_capita_g_day(food, households, items, ["State", "Sector"])
    assert result.loc[0, "n_hh"] == 2
    assert result.loc[0, "g_day"] == pytest.approx(57.142857)


def test_units_gm_and_number(households):
    items = hces.load_items(ITEMS_CSV).query("item_code in ['256', '190']")
    metadata = items.set_index("item_code")
    assert metadata.at["256", "unit"] == "g"
    assert metadata.at["256", "kg_per_unit"] == 0.001
    assert metadata.at["190", "unit"] == "no."
    assert metadata.at["190", "kg_per_unit"] == 0.05
    assert metadata.at["190", "unit_converted"]
    assert "USDA" in metadata.at["190", "kg_per_unit_source"]
    food = food_for_a(households, {"256": 70, "190": 7})
    result = hces.per_capita_g_day(food, households, items, []).set_index("item_code")
    assert result.at["256", "g_day"] == pytest.approx(2)
    assert result.at["190", "g_day"] == pytest.approx(10)


def test_recall_30_vs_7(households):
    items = hces.load_items(ITEMS_CSV).query("item_code in ['061', '202']")
    food = food_for_a(households, {"061": 2.1, "202": 2.1})
    result = hces.per_capita_g_day(food, households, items, ["Sector"]).set_index("item_code")
    assert result.at["061", "g_day"] == pytest.approx(14)
    assert result.at["202", "g_day"] == pytest.approx(60)


def test_domain_with_no_item_records_is_zero(households):
    households.loc[1, "State"] = "32"
    items = hces.load_items(ITEMS_CSV).query("item_code == '202'")
    result = hces.per_capita_g_day(
        food_for_a(households, {"202": 2}), households, items, ["State"]
    ).set_index("State")
    assert result.at["32", "g_day"] == 0
    assert result.at["32", "n_hh"] == 1


def test_weighted_quantile_uses_cumulative_weight():
    assert hces.weighted_quantile([20, 100, 10], [9, 1, 1], 0.9) == 20


def test_p90_uses_consumer_households_and_weights_people(households):
    households.loc[1, "Multiplier"] = 4000
    items = hces.load_items(ITEMS_CSV).query("item_code in ['202', '256']")
    food_a = food_for_a(households, {"202": 0.28, "256": 28})
    food_b = food_for_a(households.iloc[[1]], {"202": 1.4})
    result = hces.p90_g_day(
        pd.concat([food_a, food_b]), households, items, []
    ).set_index("item_code")
    assert result.at["202", "g_day"] == pytest.approx(10)
    assert result.at["202", "n_hh"] == 2
    assert result.at["256", "g_day"] == pytest.approx(1)
    assert result.at["256", "n_hh"] == 1


@pytest.mark.skipif(not (SOURCES / "hces_vol2.pdf").is_file(), reason="MoSPI questionnaire absent")
def test_item_build_reproduces_published_codes():
    build = runpy.run_path(ROOT / "src" / "02_hces_items.py")["build_items"]
    items, comparison = build(SOURCES / "hces_vol2.pdf", SOURCES / "hces_layout.xlsx")
    pd.testing.assert_frame_equal(items, hces.load_items(ITEMS_CSV))
    assert comparison["item_code"].is_unique
    assert set(comparison["item_code"]) == set(items["item_code"])
    assert items.set_index("item_code").at["223", "unit"] == "no."
    assert items.set_index("item_code").at["059", "section"] == "5.1"


@pytest.mark.skipif(not HCES_ZIP.is_file(), reason="Licensed MoSPI HCES archive absent")
def test_validation_rice():
    # Statements 5R/5U group rice and wheat with their products, including free and PDS quantities.
    rice = ["061", "101", "102", "103", "105", "106"]
    wheat = ["062", "107", "108", "110", "111", "112", "114"]
    items = hces.load_items(ITEMS_CSV)
    households = hces.read_households(HCES_ZIP)
    state_names = hces.load_state_names(SOURCES / "hces_statecode.xlsx")
    karnataka = next(state for state, name in state_names.items() if name == "Karnataka")
    for domains, targets in [
        (["Sector"], [(("1",), rice, 5.065), (("2",), rice, 4.193)]),
        (["State", "Sector"], [((karnataka, "1"), rice, 5.211), ((karnataka, "1"), wheat, 1.133)]),
    ]:
        result = hces.per_capita_g_day(
            hces.read_food(HCES_ZIP), households, items[items["item_code"].isin(rice + wheat)], domains
        )
        for domain, codes, kg_per_30_days in targets:
            selection = result[result["item_code"].isin(codes)]
            for column, value in zip(domains, domain, strict=True):
                selection = selection[selection[column] == value]
            kg = selection["g_day"].sum() * 30 / 1000
            assert kg == pytest.approx(kg_per_30_days, rel=0.015)

