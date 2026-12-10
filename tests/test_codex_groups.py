"""The frozen plan's P4 decisions and no-diet imputation both need a Codex group for every crop."""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return pd.read_csv(ROOT / name, dtype=str, keep_default_na=False)


def test_every_single_crop_has_a_codex_group():
    groups = _read("data/codex_crop_groups.csv")
    crops = _read("data/crop_diet_map.csv")["crop_key"]
    single = crops[~crops.str.startswith("group:")]
    mapped = dict(zip(groups["crop_key"], groups["codex_group"]))
    assert [crop for crop in single if len(mapped.get(crop, "")) != 2] == []
    assert groups["crop_key"].is_unique
    assert (groups["codex_code"].str[:2].eq(groups["codex_group"]) | groups["codex_code"].eq("")).all()


def test_set_cover_decides_by_crop_group():
    cover = _read("outputs/p4_cover.csv")
    assert (~cover["codex_group"].str.startswith("crop:")).any()


def test_crop_without_diet_data_is_imputed_in_the_sensitivity():
    table = pd.read_csv(ROOT / "outputs" / "p3_sensitivity.csv")
    table = table[table["scenario"].eq("S1_codex_eu")]
    wide = table.pivot(index="residue_def_key", columns="sensitivity", values="pct_adi_national")
    assert (wide["X_nodiet_impute"] - wide["primary"]).abs().gt(1e-9).any()
