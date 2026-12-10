import pytest
import pytest
from pathlib import Path

import pandas as pd

from mgp.benchmarks import rice_basis_row, definition_differs, parse_eu_mrl, pick_s1


def test_codex_commodity_beats_group():
    commodity = {"cxl_level": "commodity", "cxl_mrl": "0.5"}
    eu = {"mrl": "0.2"}
    assert pick_s1(commodity, eu) == (0.5, "codex_commodity")


def test_eu_used_when_no_codex():
    assert pick_s1({"cxl_level": "none", "cxl_mrl": ""}, {"mrl": "0.2"}) == (0.2, "eu")


def test_eu_loq_star_is_none():
    parsed = parse_eu_mrl("0.01*")
    assert parsed == (None, True)
    assert pick_s1({"cxl_level": "none", "cxl_mrl": ""}, {"mrl": "0.01*"}) == (None, "none")


def test_definition_differs_flag():
    assert definition_differs("Parent + metabolite A expressed as parent", "Parent")
    assert not definition_differs("Parent expressed as parent", "Parent")


def test_group_limit_used_before_eu():
    assert pick_s1({"cxl_level": "group", "cxl_mrl": "0.4"}, {"mrl": "0.2"}) == (0.4, "codex_group")


def test_all_915_rows():
    root = Path(__file__).resolve().parents[1]
    result = pd.read_csv(root / "data" / "benchmarks.csv")
    pairs = pd.read_csv(root / "data" / "study24" / "outputs" / "census_pairs.csv")
    expected = pairs.loc[pairs.category.eq("registered_no_mrl"), ["pesticide_key", "crop_key"]]
    assert len(result) == 915
    assert not result.duplicated(["pesticide_key", "crop_key"]).any()
    assert set(map(tuple, result[["pesticide_key", "crop_key"]].to_numpy())) == set(
        map(tuple, expected.to_numpy())
    )
    product_map = pd.read_csv(root / "data" / "eu_product_map.csv", dtype=str).fillna("")
    assert len(product_map) == expected.crop_key.nunique() == 72
    assert product_map.eu_product_code.ne("").all()


def test_dried_commodity_limit_is_replaced_by_the_fresh_pepper_limit():
    from mgp.benchmarks import fresh_basis_row

    dried = {"codex_name": "X (1)", "cxl_level": "commodity", "cxl_mrl": "4",
             "cxl_commodity": "Peppers chili, dried"}
    table = [
        {"codex_name": "X (1)", "commodity": "Peppers chili, dried", "mrl": "4", "notes": ""},
        {"codex_name": "X (1)", "commodity": "Fruiting vegetables, other than cucurbits (group)",
         "mrl": "0.9", "notes": ""},
        {"codex_name": "X (1)", "commodity": "Peppers (subgroup)", "mrl": "0.4", "notes": ""},
        {"codex_name": "Y (2)", "commodity": "Peppers chili", "mrl": "7", "notes": ""},
    ]

    chosen = fresh_basis_row(dried, table)

    assert (chosen["cxl_mrl"], chosen["cxl_level"]) == ("0.4", "group")
    assert chosen["cxl_commodity"] == "Peppers (subgroup)"


def test_dried_only_limit_gives_no_fresh_benchmark():
    from mgp.benchmarks import fresh_basis_row

    dried = {"codex_name": "X (1)", "cxl_level": "commodity", "cxl_mrl": "50",
             "cxl_commodity": "Peppers chili, dried"}
    table = [
        {"codex_name": "X (1)", "commodity": "Peppers chili, dried", "mrl": "50", "notes": ""},
        {"codex_name": "X (1)", "commodity": "Fruiting vegetables, other than cucurbits (group)",
         "mrl": "1", "notes": "Except chilli pepper."},
    ]

    assert fresh_basis_row(dried, table) is None


def test_fresh_commodity_row_is_left_alone():
    from mgp.benchmarks import fresh_basis_row

    row = {"codex_name": "X (1)", "cxl_level": "commodity", "cxl_mrl": "3",
           "cxl_commodity": "Peppers chili"}

    assert fresh_basis_row(row, []) == row


@pytest.mark.parametrize(
    ("residue_name", "pesticide_key", "differs"),
    [
        ("Tebuconazole  (R)", "tebuconazole", False),
        ("Bifenthrin (sum of isomers) (F)", "bifenthrin", False),
        ("Mepiquat (sum of mepiquat and its salts, expressed as mepiquat chloride)", "mepiquat chloride", False),
        ("Carbendazim and benomyl (sum of benomyl and carbendazim expressed as carbendazim) (R)", "carbendazim", True),
        ("Carbofuran (sum of carbofuran (including any carbofuran generated from carbosulfan)) (R)", "carbosulfan", True),
        ("Quizalofop (sum of quizalofop, its salts, its esters (including propaquizafop))", "propaquizafop", True),
        ("Methylisothiocyanate (resulting from the use of dazomet or metam)", "dazomet", True),
    ],
)
def test_eu_residue_definition_is_compared(residue_name, pesticide_key, differs):
    from mgp.benchmarks import eu_definition_differs

    assert eu_definition_differs(residue_name, pesticide_key) is differs


@pytest.mark.parametrize(
    ("residue_name", "pesticide_key", "fssai_def", "differs"),
    [
        ("Carbendazim and benomyl (sum of benomyl and carbendazim expressed as carbendazim) (R)",
         "carbendazim", "names carbendazim (sum with benomyl, expressed as carbendazim)", False),
        ("Spinetoram (sum of spinetoram-J and spinetoram-L) (F) (A)",
         "spinetoram", "names spinetoram (+ metabolites)", True),
    ],
)
def test_eu_definition_is_compared_with_the_fssai_wording(residue_name, pesticide_key, fssai_def, differs):
    from mgp.benchmarks import eu_definition_differs

    assert eu_definition_differs(residue_name, pesticide_key, fssai_def) is differs


def _rice_cxl(**limits):
    names = {"paddy": "Rice", "husked": "Rice, husked", "polished": "Rice, polished"}
    return [{"codex_name": "X (1)", "commodity": names[k], "mrl": v, "notes": ""} for k, v in limits.items()]


@pytest.mark.parametrize("cxl, commodity, limit, factor", [
    (_rice_cxl(paddy="3", husked="1.5", polished="0.4"), "Rice, polished", "0.4", 0.66),
    (_rice_cxl(paddy="3", husked="1.5"), "Rice, husked", "1.5", 0.66),
    (_rice_cxl(husked="0.02"), "Rice, husked", "0.02", 0.66),
    (_rice_cxl(paddy="3"), "Rice", "3", 1.0),
])
def test_rice_takes_the_codex_limit_for_the_rice_households_eat(cxl, commodity, limit, factor):
    row = {"codex_name": "X (1)", "cxl_level": "commodity", "cxl_mrl": "3", "cxl_commodity": "Rice"}
    got = rice_basis_row(row, cxl)
    assert (got["cxl_commodity"], got["cxl_mrl"]) == (commodity, limit)
    assert got["basis_factor"] == pytest.approx(factor)
