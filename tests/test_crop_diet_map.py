"""Checks for the crop-to-HCES crosswalk and its independent second build."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
PAIRS = ROOT / "data" / "study24" / "outputs" / "census_pairs.csv"
BUILD_A = ROOT / "data" / "crop_diet_map.csv"
BUILD_B = ROOT / "data" / "crop_diet_map_build2.csv"
REQUIRED = {
    "crop_key",
    "hces_item_codes",
    "raw_factor",
    "factor_source",
    "status",
    "note",
}


def _food_crops() -> set[str]:
    pairs = pd.read_csv(PAIRS, dtype=str, keep_default_na=False)
    tmdi = pairs.loc[
        pairs["category"].isin({"registered_with_mrl", "registered_no_mrl"})
        & pairs["stratum"].isin({"field_crop", "stored_product"})
    ]
    return set(tmdi["crop_key"])


def _mapping(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert REQUIRED <= set(frame.columns)
    return frame


def _aligned_values(row: pd.Series) -> tuple[list[str], list[float]]:
    codes = row["hces_item_codes"].split(";") if row["hces_item_codes"] else []
    factors = [float(value) for value in row["raw_factor"].split(";") if value]
    if not codes and factors == [1.0]:
        factors = []
    if len(factors) == 1 and len(codes) > 1:
        factors *= len(codes)
    assert len(codes) == len(factors), f"{row['crop_key']}: item codes and factors must align"
    return codes, factors


def test_every_food_crop_mapped() -> None:
    mapping = _mapping(BUILD_A)
    assert mapping["crop_key"].is_unique
    assert set(mapping["crop_key"]) == _food_crops()


def test_factors_positive_sourced() -> None:
    for path in (BUILD_A, BUILD_B):
        mapping = _mapping(path)
        for _, row in mapping.iterrows():
            codes, factors = _aligned_values(row)
            if row["status"] == "no_diet_data":
                assert not codes
                continue
            assert all(code.isdigit() and len(code) == 3 for code in codes)
            assert factors and all(math.isfinite(value) and value > 0 for value in factors)
            if any(not math.isclose(value, 1.0) for value in factors):
                assert row["factor_source"].strip(), (path.name, row["crop_key"])
            assert row["status"] in {"mapped", "grouped", "no_diet_data"}
            assert row["note"].strip(), (path.name, row["crop_key"])


def test_cotton_to_cottonseed_oil() -> None:
    mapping = _mapping(BUILD_A).set_index("crop_key")
    row = mapping.loc["cottonseed"]
    codes, factors = _aligned_values(row)
    assert "184" in codes
    factor = factors[codes.index("184")]
    assert math.isclose(factor, 1 / 0.14, rel_tol=0, abs_tol=1e-6)
    assert "FAO" in row["factor_source"]
    assert row["status"] == "grouped"


def test_builds_reconciled() -> None:
    first = _mapping(BUILD_A).set_index("crop_key").sort_index()
    second = _mapping(BUILD_B).set_index("crop_key").sort_index()
    assert set(first.index) == set(second.index)
    compared = ["hces_item_codes", "status"]
    for crop in first.index:
        first_codes, first_factors = _aligned_values(first.loc[crop])
        second_codes, second_factors = _aligned_values(second.loc[crop])
        factor_disagrees = len(first_factors) != len(second_factors) or any(
            not math.isclose(left, right, rel_tol=0, abs_tol=1e-9)
            for left, right in zip(first_factors, second_factors)
        )
        if any(first.at[crop, column] != second.at[crop, column] for column in compared) or factor_disagrees:
            notes = f"{first.at[crop, 'note']} {second.at[crop, 'note']}".casefold()
            assert any(
                marker in notes
                for marker in (
                    "rule", "questionnaire", "grouped", "fao", "no item", "no diet",
                    "item", "basket", "not named", "not separated", "crop-specific",
                )
            ), f"unexplained build disagreement for {crop}"


def _factors(crop: str) -> dict[str, float]:
    codes, factors = _aligned_values(_mapping(BUILD_A).set_index("crop_key").loc[crop])
    return dict(zip(codes, factors))


def test_rice_is_converted_to_paddy_equivalent() -> None:
    rice = _factors("rice")
    assert set(rice) == {"061", "101", "102", "103", "105", "106"}
    assert all(math.isclose(value, 1 / 0.66, abs_tol=1e-6) for value in rice.values())


def test_wheat_and_chickpea_include_their_flour_products() -> None:
    assert set(_factors("wheat")) == {"062", "107", "108", "110", "111", "112", "114"}
    assert set(_factors("chickpea")) == {"072", "141", "142", "150"}


def test_coconut_oil_is_converted_through_copra_to_coconut() -> None:
    assert math.isclose(_factors("coconut")["183"], 1 / (0.62 * 0.21), abs_tol=1e-6)


def test_dry_chillies_enter_as_fresh_equivalent() -> None:
    assert _factors("chilli") == {"207": 1.0, "256": 10.0}


def test_food_grain_group_lists_items_not_subtotals() -> None:
    grains = _factors("group:food grains")
    assert not {"129", "159"} & set(grains)
    for crop in ("rice", "wheat", "maize", "sorghum", "pearl millet", "black gram", "chickpea"):
        for code, factor in _factors(crop).items():
            assert math.isclose(grains[code], factor, abs_tol=1e-6), (crop, code)
