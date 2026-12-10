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
