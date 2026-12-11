"""Review fixes of 11 Dec 2026: curated source names, copper, sulfur, non-IRAC organophosphates."""
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def built():
    module = runpy.run_path(str(ROOT / "src" / "05_hazard_adi.py"))
    pinned = module["_pinned_keys"]()
    sources = module["_read_official_sources"]()
    curated = module["load_curated_matches"](ROOT / "data" / "hazard_name_matches.csv")
    ids, hazards, _, eu_matches, classes = module["build_assessments"](pinned, sources, curated)
    eu = module["build_eu_adi_partial"](eu_matches)
    eu = module["apply_copper_group"](eu, sources["eu_active_substances"])
    page_adi = module["pd"].read_csv(ROOT / "data" / "pesticide_adi_jmpr_partial.csv")
    adi = module["build_adi"](ids, page_adi.fillna({"residue_definition_text": ""}), eu, classes)
    return hazards.set_index("pesticide_key"), adi


@pytest.mark.parametrize("key, tier", [
    ("haloxyfop-p-methyl", "3"), ("triflumizole", "3"), ("ethylene dichloride", "3"),
    ("dimethenamid-p", "2"), ("iprobenfos", "2"),
])
def test_curated_names_reach_the_tier(built, key, tier):
    assert built[0].at[key, "tier"] == tier


def test_copper_salts_share_one_definition_with_the_eu_group_adi(built):
    adi = built[1]
    row = adi[adi["residue_def_key"].eq("copper compounds")].iloc[0]
    assert set(row["pesticide_keys"].split(";")) == {
        "copper hydroxide", "copper oxychloride", "copper sulfate", "copper sulfate tribasic"}
    assert float(row["adi_mg_kg_bw"]) == pytest.approx(0.07) and row["adi_source"] == "eu"


@pytest.mark.parametrize("key, adi_type, value", [
    ("sulfur", "not_specified", None), ("iprobenfos", "none", 0.0003), ("chlorpyrifos", "none", 0.0003),
])
def test_surrogate_and_not_needed(built, key, adi_type, value):
    row = built[1].set_index("residue_def_key").loc[key]
    assert row["adi_type"] == adi_type
    if value is None:
        assert module_isnan(row["adi_mg_kg_bw"])
    else:
        assert float(row["adi_mg_kg_bw"]) == pytest.approx(value)


def module_isnan(value):
    import pandas as pd
    return pd.isna(value)


def test_dithiocarbamate_definitions_carry_their_cs2_factor(built):
    """Limits are in mg CS2/kg, ADIs in mg parent: factor = molecular weight per unit / (CS2 units x 76.14)."""
    adi = built[1].set_index("residue_def_key")
    group = "total dithiocarbamates determined as cs2 evolved during acid digestion and expressed as mg cs2 kg"
    expected = {"ziram": 2.01, "thiram": 1.58, "propineb": 1.90, group: 1.78}
    for key, factor in expected.items():
        key = next(k for k in adi.index if k.startswith(key[:30]))
        assert float(adi.at[key, "cs2_factor"]) == pytest.approx(factor, abs=0.006), key
    assert float(adi.at["sulfur", "cs2_factor"]) == 1.0


def test_cs2_factor_raises_the_parent_intake_in_both_calculations():
    import pandas as pd

    from mgp.intake import tmdi
    from mgp.priority import pair_contribution

    pairs = pd.DataFrame({"pesticide_key": ["ziram"], "crop_key": ["tomato"], "limit": [0.6]})
    cons = pd.DataFrame({"domain": ["national"], "crop_key": ["tomato"], "g_day": [100.0], "share": [1.0]})
    adi = pd.DataFrame({"residue_def_key": ["ziram"], "pesticide_keys": ["ziram"], "adi_mg_kg_bw": [0.003],
                        "adi_type": ["numeric"], "cs2_factor": [2.0]})
    plain = 100 * 0.6 * 100 / (1000 * 60) / 0.003
    assert tmdi(pairs, cons, adi, 60)["pct_adi"].iloc[0] == pytest.approx(2 * plain)
    assert pair_contribution(pairs, cons, adi, 60)["pct_adi"].iloc[0] == pytest.approx(2 * plain)
