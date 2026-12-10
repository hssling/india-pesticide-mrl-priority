import re
from pathlib import Path

import pandas as pd
import pytest

from mgp import sources

ROOT = Path(__file__).resolve().parents[1]
HCES_ZIP = ROOT.parents[1] / "data_local" / "hces2023_24" / "HCES_Data_2023-24_Csv.zip"
HCES_SHA = "acf7b9cc840676fb812c05c48f09fa034955fe2cad5112e6d9b6d852f5f2e267"
STUDY24_FILES = [
    "outputs/census_pairs.csv", "outputs/q4_codex.csv", "outputs/q7_defaults.csv", "outputs/q3_pesticides.csv",
    "outputs/q3_shared_definitions.csv", "outputs/label_claims_raw.csv", "outputs/names_crops.csv",
    "outputs/names_pesticides.csv", "data/codex_cxl.csv", "data/codex_pesticides.csv", "data/codex_pages.csv",
    "data/crop_map.csv", "data/pesticide_synonyms.csv",
]


def test_register_hashes_every_file():
    reg = pd.read_csv(ROOT / "data" / "source_register.csv", dtype=str)
    arch = reg[reg.status == "archived"]
    assert len(arch) > 0
    for _, r in arch.iterrows():
        assert re.fullmatch(r"[0-9a-f]{64}", r.sha256)
        assert sources.sha256(ROOT / r.file) == r.sha256, r.source_id


def test_study24_manifest_complete():
    man = pd.read_csv(ROOT / "data" / "study24" / "MANIFEST.csv", dtype=str)
    names = set(man.path)
    for f in STUDY24_FILES:
        assert f in names, f
    assert (man.path.str.startswith("codex_pages/")).sum() == 241  # 240 pesticide pages + index
    for _, r in man.iterrows():
        assert sources.sha256(ROOT / "data" / "study24" / r.path) == r.sha256, r.path
    assert set(man.tag) == {"v1.0.1"}


def test_hces_zip_hash():
    if not HCES_ZIP.exists():
        pytest.skip("HCES zip absent (author download, data_local); hash not checkable here")
    assert sources.sha256(HCES_ZIP) == HCES_SHA


def test_multiline_html_is_not_read_as_csv():
    from mgp.sources import _kind

    assert _kind(b"\r\n<!DOCTYPE html>\r\n<html>\r\n<body></body></html>\r\n") == "html"
