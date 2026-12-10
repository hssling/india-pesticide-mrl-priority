"""Display tables must agree with the analysis outputs they summarise."""
import runpy
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def display():
    return runpy.run_path(str(ROOT / "src" / "10_display.py"))


def test_table1_totals_match_the_hazard_profile(display):
    table = display["table1"]().set_index("Hazard tier")
    profile = pd.read_csv(ROOT / "outputs" / "p1_hazard_profile.csv", dtype={"tier": str})
    total = table.loc["All"]
    assert total["Pesticides"] == 226 and total["Uncovered pairs"] == 915
    assert total["Residue definitions"] == profile["residue_def_key"].nunique()
    parts = table.drop(index="All")
    assert (parts.sum() == total).all()


def test_stored_tables_are_current(display):
    for name, build in (("table1", display["table1"]), ("table2", display["table2"]),
                        ("p5_state_gap", display["state_values"])):
        stored = pd.read_csv(ROOT / "outputs" / f"{name}.csv", dtype={"code": str, "Hazard tier": str})
        pd.testing.assert_frame_equal(stored, build().reset_index(drop=True), check_dtype=False)


def test_every_state_has_one_tile(display):
    assert sorted(display["state_values"]()["code"]) == sorted(display["TILES"])
