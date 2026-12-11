"""Corrections from the author's recheck of the source matches (11 Dec 2026)."""
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# WHO classifies the free acid; the registered pesticide is its ester.
ACID_FOR_ESTER = ("fluthiacet-methyl", "chlorimuron-ethyl", "fluroxypyr-meptyl", "pyrazosulfuron-ethyl",
                  "haloxyfop-p-methyl")


@pytest.fixture(scope="module")
def module():
    return runpy.run_path(str(ROOT / "src" / "05_hazard_adi.py"))


def assess(module, corrections):
    curated = module["load_curated_matches"](ROOT / "data" / "hazard_name_matches.csv")
    return module["build_assessments"](module["_pinned_keys"](), module["_read_official_sources"](), curated,
                                       corrections)


@pytest.fixture(scope="module")
def built(module):
    ids, hazards, audit, *_ = assess(module, module["load_corrections"](ROOT / "data" / "author_corrections.csv"))
    return (ids.set_index("pesticide_key"), hazards.set_index("pesticide_key"),
            audit.set_index(["pesticide_key", "source_id"]))


@pytest.mark.parametrize("key", ACID_FOR_ESTER)
def test_a_who_class_for_the_free_acid_is_not_applied_to_the_ester(built, key):
    _, hazards, audit = built
    assert hazards.fillna("").at[key, "who_class"] == ""
    assert audit.at[(key, "who_hazard_2019"), "match_status"] == "not_same_substance"


@pytest.mark.parametrize("key, tier", [("fluthiacet-methyl", "3"), ("haloxyfop-p-methyl", "3"),
                                       ("chlorimuron-ethyl", "1"), ("fluroxypyr-meptyl", "1"),
                                       ("pyrazosulfuron-ethyl", "data_poor"), ("triflumizole", "3")])
def test_tiers_after_the_corrections(built, key, tier):
    assert built[1].at[key, "tier"] == tier


def test_triflumizole_takes_its_current_cas_number(built):
    ids, _, audit = built
    assert ids.at["triflumizole", "cas"] == "68694-11-1"
    assert audit.at[("triflumizole", "identity_cas"), "match_status"] == "author_resolved"


@pytest.mark.parametrize("key", ["beta-cyfluthrin", "copper hydroxide", "copper oxychloride", "copper sulfate",
                                 "copper sulfate tribasic"])
def test_group_and_combined_review_entries_say_so(built, key):
    _, hazards, audit = built
    assert audit.at[(key, "epa_carc"), "match_note"]
    assert hazards.at[key, "epa_descriptor"]


def test_a_correction_that_matches_nothing_is_an_error(module):
    import pandas as pd

    bogus = pd.DataFrame([{"pesticide_key": "no such pesticide", "source_id": "who_hazard_2019",
                           "action": "not_same_substance", "value": "", "reason": "x"}])
    with pytest.raises(ValueError, match="no such pesticide"):
        assess(module, bogus)
