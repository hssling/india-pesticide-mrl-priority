"""Build and validate the crop-to-HCES item crosswalk for study 25."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
PAIR_PATH = ROOT / "data" / "study24" / "outputs" / "census_pairs.csv"
ITEM_PATH = ROOT / "data" / "hces_items.csv"
OUTPUT_PATH = ROOT / "data" / "crop_diet_map.csv"
BUILD2_PATH = ROOT / "data" / "crop_diet_map_build2.csv"
OUTPUT_COLUMNS = [
    "crop_key",
    "hces_item_codes",
    "raw_factor",
    "factor_source",
    "status",
    "note",
]

# Each raw_factor is positionally aligned with hces_item_codes. This retains
# one row per crop while allowing a crop represented by multiple HCES items
# (for example sugar and gur) to use its item-specific conversion factor.
_FAO_INDIA = "FAO Technical Conversion Factors, India, p. 376, https://www.fao.org/fileadmin/templates/ess/documents/methodology/tcf.pdf#page=388"
_FAO_INDIA_P375 = "FAO Technical Conversion Factors, India, p. 375, https://www.fao.org/fileadmin/templates/ess/documents/methodology/tcf.pdf#page=387"
_FAO_INDIA_P377 = "FAO Technical Conversion Factors, India, p. 377, https://www.fao.org/fileadmin/templates/ess/documents/methodology/tcf.pdf#page=389"
_FAO_INDIA_P378 = "FAO Technical Conversion Factors, India, p. 378, https://www.fao.org/fileadmin/templates/ess/documents/methodology/tcf.pdf#page=390"


def _entry(
    codes: str = "",
    factors: tuple[float, ...] = (),
    *,
    status: str = "mapped",
    note: str,
    source: str = "",
) -> tuple[str, tuple[float, ...], str, str, str]:
    return codes, factors, source, status, note


# Items behind the cereal and pulse subtotals. Coarse grains are listed by
# crop; the unnamed remainder of the coarse-grain aggregates is not counted.
_COARSE = "055;056;057;058;059;060;063;064;065;066;067;068;115;116;117;118;120;121;122"
_PULSES = "071;072;140;141;142;143;144;145;146;148;150;152;158"
_RICE = "061;101;102;103;105;106"
_WHEAT = "062;107;108;110;111;112;114"
_FOOD_GRAINS = (
    ";".join((_RICE, _WHEAT, _COARSE, _PULSES)),
    (1 / 0.66,) * 6 + (1 / 0.90,) * 7 + (1.0,) * (len(_COARSE.split(";")) + len(_PULSES.split(";"))),
)

# The map follows the specific questionnaire line where one exists. General
# HCES baskets are retained as grouped rather than split among their crops.
MAPPING: dict[str, tuple[str, tuple[float, ...], str, str, str]] = {
    "acid lime": _entry("216", (1,), status="grouped", note="HCES lemon item is the closest nimbu proxy; it does not identify acid lime separately."),
    "apple": _entry("236", (1,), note="Dedicated fresh-apple item."),
    "banana": _entry("220", (1,), note="Dedicated banana item; HCES item table converts count to kg."),
    "barley": _entry("058;066;118", (1, 1, 1), note="Use all named barley questionnaire codes; aggregate coarse-grain totals are not allocated."),
    "bean": _entry("215", (1,), status="grouped", note="Generic vegetable beans map to the mixed beans/barbati item; species are not reported separately."),
    "ber": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; ber is not named separately."),
    "betel leaf": _entry(status="no_diet_data", note="No betel-leaf item in the HCES questionnaire."),
    "bitter gourd": _entry("213", (1,), status="grouped", note="HCES gourd and pumpkin basket."),
    "black gram": _entry("145", (1,), note="Dedicated urd item."),
    "black pepper": _entry("255", (1,), note="Dedicated black-pepper item; gram-to-kg conversion is in the HCES item table."),
    "bottle gourd": _entry("213", (1,), status="grouped", note="HCES gourd and pumpkin basket."),
    "brinjal": _entry("203", (1,), note="Dedicated brinjal item."),
    "cabbage": _entry("212", (1,), note="Dedicated cabbage item."),
    "capsicum": _entry("217", (1,), status="grouped", note="Other-vegetables basket; capsicum is not named separately."),
    "cardamom": _entry("261", (1,), status="grouped", note="Other-spices basket; cardamom is not named separately."),
    "cashew": _entry("243", (1,), note="Dedicated cashew-nut item."),
    "cassava": _entry("139", (5,), status="grouped", note="HCES cereal-substitute basket includes tapioca; FAO India tapioca extraction is applied to this grouped proxy.", source=f"{_FAO_INDIA_P375}: cassava tapioca extraction 20%"),
    "cauliflower": _entry("211", (1,), note="Dedicated cauliflower item."),
    "cherry": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; cherry is not named separately."),
    "chickpea": _entry("072;141;142;150", (1, 1, 1, 1), note="Free gram, split gram, whole gram, and besan/gram products questionnaire items."),
    "chilli": _entry("207;256", (1, 10), note="Green chillies plus dry chillies converted to fresh equivalent with the JMPR generic drying factor of 10.", source="FAO/JMPR 2007 dried chilli pepper evaluation: generic drying factor 10, https://www.fao.org/fileadmin/templates/agphome/documents/Pests_Pesticides/JMPR/Evaluation07/Driedchilli.pdf"),
    "cluster bean": _entry("215", (1,), status="grouped", note="Beans and barbati basket; cluster bean is not named separately."),
    "coconut": _entry(
        "224;225;240;183",
        (1, 1, 1 / 0.21, 1 / (0.62 * 0.21)),
        note="Fresh and green coconut, copra, and coconut-oil items; product forms use their own FAO India factors.",
        source=f"{_FAO_INDIA}: copra yield 21%; coconut-oil extraction 62% of copra (oil = 13% of coconut); {_FAO_INDIA_P377}",
    ),
    "coffee": _entry("273", (1 / 0.80,), note="Coffee powder item; green-bean equivalent uses the FAO India roasted-coffee yield, while instant and roasted forms cannot be separated.", source=f"{_FAO_INDIA_P378}: roasted-coffee yield 80%"),
    "coriander": _entry("253", (1,), note="Dedicated coriander item; gram-to-kg conversion is in the HCES item table."),
    "cottonseed": _entry(
        "184",
        (1 / 0.14,),
        status="grouped",
        note="HCES has no dedicated cottonseed-oil item; refined mixed oil is retained as a grouped upper-bound proxy, not a crop-specific observation.",
        source=f"{_FAO_INDIA_P377}: cottonseed-oil extraction 14%",
    ),
    "cowpea": _entry("148;215", (1, 1), status="grouped", note="Other pulses and beans/barbati baskets cover dry cowpea and fresh pods without species-level separation."),
    "cucumber": _entry("217", (1,), status="grouped", note="Other-vegetables basket; cucumber is not named separately."),
    "cucurbits": _entry("213;217;222;232", (1, 1, 1, 1), status="grouped", note="Gourd/pumpkin, other vegetables, watermelon, and melon questionnaire items; these baskets also include unrelated produce."),
    "cumin": _entry("252", (1,), note="Dedicated cumin item; gram-to-kg conversion is in the HCES item table."),
    "finger millet": _entry("059;067;121", (1, 1, 1), note="Use all named ragi questionnaire codes; aggregate coarse-grain totals are not allocated."),
    "french bean": _entry("215", (1,), status="grouped", note="Beans and barbati basket; french bean is not named separately."),
    "garlic": _entry("251", (1,), note="Dedicated garlic item; gram-to-kg conversion is in the HCES item table."),
    "gherkin": _entry("217", (1,), status="grouped", note="Other-vegetables basket; gherkin is not named separately."),
    "ginger": _entry("250", (1,), note="Dedicated ginger item; gram-to-kg conversion is in the HCES item table."),
    "grape": _entry("237", (1,), note="Dedicated grapes item."),
    "grapefruit": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; grapefruit is not named separately."),
    "green gram": _entry("143", (1,), note="Dedicated moong item."),
    "groundnut": _entry(
        "241;182",
        (1, 1 / 0.43),
        note="Raw groundnut and groundnut-oil items; oil is converted to raw-groundnut equivalent.",
        source=f"{_FAO_INDIA}: groundnut-oil extraction 43%",
    ),
    "group:citrus": _entry("216;228", (1, 1), status="grouped", note="Citrus-relevant lemon and orange/sweet-lime items; residual fruit is excluded because citrus cannot be identified within it."),
    "group:dry fruits": _entry("008;010;242;246;247", (1, 1, 1, 1, 1), status="grouped", note="Apricot, dry fig, dates, raisins, and other-dry-fruit items; no group allocation is possible."),
    "group:food grains": _entry(*_FOOD_GRAINS, status="grouped", note="Every named cereal and pulse item with the same raw-commodity factor as its crop, so overlaps with single-crop uses can be removed.", source=f"{_FAO_INDIA_P375}: rice 66%, wheat flour 90%"),
    "group:nuts": _entry("243;245", (1, 1), status="grouped", note="Cashew and other-nuts basket; no group allocation is possible."),
    "group:oil seeds": _entry("241;260", (1, 1), status="grouped", note="Named groundnut and unsplit oilseeds items; oils are excluded because their conversion factors differ by seed."),
    "group:processed food": _entry(status="no_diet_data", note="No single HCES raw-food item represents the broad processed-food group."),
    "group:spices": _entry("250;251;252;253;254;255;256;257;258;261;263", (1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1), status="grouped", note="Non-subtotal spice questionnaire items; the HCES subtotal also includes oilseeds and is not added."),
    "group:vegetables": _entry("200;201;202;203;204;205;206;207;208;210;211;212;213;214;215;216;217", (1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1), status="grouped", note="All non-subtotal vegetable questionnaire items; no group allocation is possible."),
    "guava": _entry("226", (1,), note="Dedicated guava item."),
    "kidney bean": _entry("148", (1,), status="grouped", note="Other pulses basket; kidney bean is not named separately."),
    "maize": _entry("057;065;117", (1, 1, 1), note="Use all named maize questionnaire codes; aggregate coarse-grain totals are not allocated."),
    "mandarin": _entry("228", (1,), status="grouped", note="HCES orange and sweet-lime basket; mandarin is not named separately."),
    "mango": _entry("231", (1,), note="Dedicated mango item."),
    "mint": _entry(status="no_diet_data", note="No mint item in the HCES questionnaire."),
    "mustard": _entry(
        "181",
        (1 / 0.36,),
        note="Dedicated mustard-oil item; FAO India rapeseed-oil yield is used as the mustard extraction proxy.",
        source=f"{_FAO_INDIA}: rapeseed/mustard-oil extraction 36%",
    ),
    "okra": _entry("208", (1,), note="Dedicated lady's-finger item."),
    "onion": _entry("201", (1,), note="Dedicated onion item."),
    "papaya": _entry("230", (1,), note="Dedicated papaya item."),
    "pea": _entry("214", (1,), note="Dedicated fresh-peas item."),
    "peach": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; peach is not named separately."),
    "pear": _entry("233", (1,), note="Dedicated pear/nashpati item."),
    "pearl millet": _entry("056;064;116", (1, 1, 1), note="Use all named bajra questionnaire codes; aggregate coarse-grain totals are not allocated."),
    "pigeon pea": _entry("140", (1,), note="Dedicated arhar/tur item."),
    "pineapple": _entry("223", (1,), note="Dedicated pineapple item; HCES item table converts count to kg."),
    "plum": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; plum is not named separately."),
    "pomegranate": _entry("238", (1,), status="grouped", note="Residual fresh-fruit item; pomegranate is not named separately."),
    "poppy": _entry("263", (1,), note="Dedicated poppy-seed item; gram-to-kg conversion is in the HCES item table."),
    "potato": _entry("200", (1,), note="Dedicated potato item."),
    "rice": _entry("061;101;102;103;105;106", (1 / 0.66,) * 6, note="Rice, chira, muri and other rice products, converted to paddy (raw commodity) equivalent.", source=f"{_FAO_INDIA_P375}: milled paddy rice 66%"),
    "ridge gourd": _entry("213", (1,), status="grouped", note="HCES gourd and pumpkin basket."),
    "safflower": _entry("184", (1 / 0.24,), status="grouped", note="Refined mixed-oil basket; safflower oil is not itemised separately, so this is grouped only.", source=f"{_FAO_INDIA}: safflower-oil extraction 24%"),
    "sesame": _entry("260", (1,), status="grouped", note="HCES oilseeds group; sesame is not split from other oilseeds."),
    "sorghum": _entry("055;063;115", (1, 1, 1), note="Use all named jowar questionnaire codes; aggregate coarse-grain totals are not allocated."),
    "soybean": _entry("184", (1 / 0.18,), status="grouped", note="Refined mixed-oil basket; soybean oil is not itemised separately, so this is grouped only.", source=f"{_FAO_INDIA}: soybean-oil extraction 18%"),
    "sugar beet": _entry(status="no_diet_data", note="No beet-sugar item; HCES sugar items cannot distinguish beet from cane."),
    "sugarcane": _entry(
        "074;171;172;173",
        (1 / 0.11, 1 / 0.11, 1 / 0.11, 1 / 0.092),
        note="Free sugar, PDS sugar, other-source sugar, and gur items; sugar and gur use their separate FAO India extraction rates.",
        source=f"{_FAO_INDIA}: cane sugar 11%; noncentrifugal sugar/gur 9.2%",
    ),
    "sunflower": _entry("184", (1 / 0.36,), status="grouped", note="Refined mixed-oil basket; sunflower oil is not itemised separately, so this is grouped only.", source=f"{_FAO_INDIA}: sunflower-oil extraction 36%"),
    "sweet orange": _entry("228", (1,), status="grouped", note="HCES orange and sweet-lime basket."),
    "tea": _entry("271", (1,), note="Tea leaf as purchased; cup-of-tea item is not used."),
    "tomato": _entry("202", (1,), note="Dedicated tomato item."),
    "turmeric": _entry("254", (1,), note="Dedicated turmeric item; gram-to-kg conversion is in the HCES item table."),
    "walnut": _entry("245", (1,), status="grouped", note="HCES other-nuts basket names walnut but does not report it separately."),
    "watermelon": _entry("222", (1,), note="Dedicated watermelon item."),
    "wheat": _entry("062;107;108;110;111;112;114", (1 / 0.90,) * 7, note="Wheat/atta, maida, suji, vermicelli and other wheat products, converted with the FAO India flour yield.", source=f"{_FAO_INDIA_P375}: wheat-flour extraction 90%"),
}


def tmdi_crops(pairs_path: Path = PAIR_PATH) -> set[str]:
    """Return crop keys in the registered-food TMDI pair universe."""
    pairs = pd.read_csv(pairs_path, dtype=str, keep_default_na=False)
    mask = pairs["category"].isin({"registered_with_mrl", "registered_no_mrl"}) & pairs[
        "stratum"
    ].isin({"field_crop", "stored_product"})
    return set(pairs.loc[mask, "crop_key"])


def build_map(
    pairs_path: Path = PAIR_PATH,
    items_path: Path = ITEM_PATH,
) -> pd.DataFrame:
    """Build the primary crop map and validate every referenced item/factor."""
    crop_keys = tmdi_crops(pairs_path)
    if crop_keys != set(MAPPING):
        missing = sorted(crop_keys - set(MAPPING))
        extra = sorted(set(MAPPING) - crop_keys)
        raise ValueError(f"crosswalk key mismatch; missing={missing}, extra={extra}")

    item_codes = set(pd.read_csv(items_path, dtype={"item_code": str})["item_code"])
    rows: list[dict[str, str]] = []
    for crop in sorted(crop_keys):
        codes, factors, source, status, note = MAPPING[crop]
        code_list = codes.split(";") if codes else []
        if len(code_list) != len(factors):
            raise ValueError(f"{crop}: item-code and conversion-factor counts differ")
        if status == "no_diet_data" and (code_list or factors):
            raise ValueError(f"{crop}: no_diet_data rows cannot reference an item")
        if status != "no_diet_data" and not code_list:
            raise ValueError(f"{crop}: mapped rows require at least one item code")
        if unknown := sorted(set(code_list) - item_codes):
            raise ValueError(f"{crop}: unknown HCES item codes: {unknown}")
        if any(not math.isfinite(factor) or factor <= 0 for factor in factors):
            raise ValueError(f"{crop}: conversion factors must be positive and finite")
        if any(not math.isclose(factor, 1.0) for factor in factors) and not source:
            raise ValueError(f"{crop}: non-unit factors require a source")
        rows.append(
            {
                "crop_key": crop,
                "hces_item_codes": ";".join(code_list),
                "raw_factor": ";".join(f"{factor:.12g}" for factor in factors),
                "factor_source": source,
                "status": status,
                "note": note,
            }
        )
    return pd.DataFrame(rows, columns=OUTPUT_COLUMNS)


def compare_builds(build_a: pd.DataFrame, build_b: pd.DataFrame) -> pd.DataFrame:
    """Return disagreements; both notes must state the rule used to resolve them."""
    a = build_a.set_index("crop_key").sort_index()
    b = build_b.set_index("crop_key").sort_index()
    if set(a.index) != set(b.index):
        raise ValueError("independent builds do not cover the same crop keys")
    columns = ["hces_item_codes", "status"]
    disagreements = []
    for crop in a.index:
        differing = [column for column in columns if str(a.at[crop, column]) != str(b.at[crop, column])]
        factor_lists: list[list[float]] = []
        for row in (a.loc[crop], b.loc[crop]):
            codes = row["hces_item_codes"].split(";") if row["hces_item_codes"] else []
            factors = [float(value) for value in str(row["raw_factor"]).split(";") if value]
            if len(factors) == 1 and len(codes) > 1:
                factors *= len(codes)
            if len(factors) != len(codes):
                if not codes and row["status"] == "no_diet_data" and factors == [1.0]:
                    factors = []
                else:
                    raise ValueError(f"{crop}: item codes and factors differ in length")
            factor_lists.append(factors)
        first_factors, second_factors = factor_lists
        if len(first_factors) != len(second_factors) or any(
            not math.isclose(left, right, rel_tol=0, abs_tol=1e-9)
            for left, right in zip(first_factors, second_factors)
        ):
            differing.append("raw_factor")
        if differing:
            if not str(a.at[crop, "note"]).strip() or not str(b.at[crop, "note"]).strip():
                raise ValueError(f"{crop}: disagreement lacks a note citing the rule")
            disagreements.append(
                {"crop_key": crop, "fields": ";".join(differing), "build_a_note": a.at[crop, "note"], "build_b_note": b.at[crop, "note"]}
            )
    return pd.DataFrame(disagreements, columns=["crop_key", "fields", "build_a_note", "build_b_note"])


def main() -> None:
    primary = build_map()
    primary.to_csv(OUTPUT_PATH, index=False)
    if BUILD2_PATH.exists():
        build_b = pd.read_csv(BUILD2_PATH, dtype=str, keep_default_na=False)
        differences = compare_builds(primary, build_b)
        print(f"Wrote {len(primary)} crop mappings; {len(differences)} build disagreements reviewed.")
    else:
        print(f"Wrote {len(primary)} crop mappings; independent build 2 is not present yet.")


if __name__ == "__main__":
    main()
