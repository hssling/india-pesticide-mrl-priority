"""The single author check: what it asks, and that the sample is reproducible."""
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def check():
    return runpy.run_path(str(ROOT / "src" / "11_author_check.py"))


def test_workbook_rows(check):
    sheets = check["build"]()
    assert [len(sheets[name]) for name in ("crops", "pesticides", "top20_limits")] == [72, 23, 20]
    assert sum(map(len, sheets.values())) <= 150
    for frame in sheets.values():
        assert list(frame.columns)[-2:] == ["Correct (Y/N)", "Note"]
        assert frame["Correct (Y/N)"].eq("").all()
    assert sheets["crops"]["Crop"].is_unique and sheets["pesticides"]["Pesticide"].is_unique


def test_sample_is_seeded_and_shows_every_source(check):
    first, second = check["build"]()["pesticides"], check["build"]()["pesticides"]
    assert first.equals(second)
    assert len(check["SOURCES"]) == 8 and set(check["SOURCES"].values()) <= set(first.columns)
    assert first[list(check["SOURCES"].values())].ne("").all().all()


def test_a_filled_workbook_is_never_overwritten(check, tmp_path):
    path = tmp_path / "check.xlsx"
    check["write"](check["build"](), path)
    stamp = path.read_bytes()
    with pytest.raises(FileExistsError):
        check["write"](check["build"](), path)
    assert path.read_bytes() == stamp


def test_chilli_rows_name_the_fresh_codex_entry_actually_used(check):
    table = check["build"]()["top20_limits"]
    chilli = table[table["Crop"].eq("chilli") & table["Codex entry"].ne("")]
    assert len(chilli) > 0 and not chilli["Codex entry"].str.contains("dried").any()


def test_crop_sheet_shows_the_share_of_a_shared_basket_that_the_crop_gets(check):
    """Author check, 11 Dec 2026: 19 rows showed the whole basket, not the crop's share."""
    import pandas as pd

    pairs = pd.DataFrame({"crop_key": ["bean", "kidney bean", "tomato"]})
    shown = check["_crops"](pairs).set_index("Crop")["All-India g per person per day"]
    reach = pd.read_csv(ROOT / "outputs" / "p2_reach.csv").drop_duplicates("crop_key").set_index("crop_key")
    for crop in shown.index:
        assert shown[crop] == pytest.approx(reach.at[crop, "g_day_national"], abs=0.006), crop


def test_top_limits_show_the_published_limit_and_what_the_screen_applied(check):
    """Author recheck, 11 Dec 2026: the published rice limit sat under a heading saying the screen used it."""
    rows = check["_top_limits"]().set_index(["Pesticide", "Crop"])
    row = rows.loc[("flutriafol", "rice")]
    assert float(row["Published limit (mg/kg)"]) == 1.5
    assert float(row["Applied to paddy-equivalent weight (mg/kg)"]) == pytest.approx(0.99)
    assert row["Codex entry"].endswith("Rice, polished")
    tomato = rows.loc[("ziram", "tomato")]
    assert tomato["Published limit (mg/kg)"] == tomato["Applied to paddy-equivalent weight (mg/kg)"]


def test_recheck_asks_only_for_rows_that_changed(check, tmp_path):
    sheets = check["build"]()
    first = sheets["pesticides"].iloc[0]["Pesticide"]
    sheets["pesticides"].loc[sheets["pesticides"].index[0], "Hazard tier given"] = "9"
    old = tmp_path / "old.xlsx"
    check["write"](sheets, old)
    again = check["build_recheck"](old)
    assert list(again) == ["changed_pesticides", "top20_limits"]
    assert again["changed_pesticides"]["Pesticide"].tolist() == [first]
    assert again["changed_pesticides"]["What changed"].str.startswith("Hazard tier given").all()
    assert len(again["top20_limits"]) == 20


def test_a_curated_match_shows_the_source_entry(check):
    shown = check["build"]()["pesticides"][list(check["SOURCES"].values())]
    assert not shown.eq("curated").any().any()


def test_marks_are_counted_from_the_filled_workbooks(check, tmp_path):
    sheets = check["build"]()
    marks = sheets["top20_limits"]
    marks.loc[:, "Correct (Y/N)"] = ["N" if i < 3 else "Y" for i in range(len(marks))]
    path = tmp_path / "filled.xlsx"
    check["write"]({"top20_limits": marks}, path)
    counted = check["summarise"]([path]).set_index("sheet")
    assert counted.loc["top20_limits", ["rows", "yes", "no", "blank"]].tolist() == [20, 17, 3, 0]
