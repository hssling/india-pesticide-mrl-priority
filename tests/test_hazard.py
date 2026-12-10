"""Hazard tiers, Codex ADI parsing, and no-ADI TTC handling."""

from __future__ import annotations

import json
from pathlib import Path
import runpy

import pytest

from mgp.hazard import (
    hazard_tier,
    parse_adi_value,
    parse_codex_page,
    parse_adi_type,
    select_adi,
)


ROOT = Path(__file__).resolve().parents[1]
CHLOROTHALONIL_PAGE = (
    ROOT
    / "data"
    / "study24"
    / "codex_pages"
    / "pest_028f9f0e-199b-f111-b8dc-70a8a5613865.html"
)


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"clp_carc": "1B", "n_sources_assessed": 1}, "3"),
        ({"iarc_group": "2B", "n_sources_assessed": 1}, "2"),
        ({"who_class": "II", "n_sources_assessed": 1}, "2"),
        ({"ache_inhibitor": True, "n_sources_assessed": 1}, "2"),
        ({"n_sources_assessed": 1}, "1"),
        ({"n_sources_assessed": 0}, "data_poor"),
        ({"eu_approved": "Approved", "n_sources_assessed": 0}, "data_poor"),
        ({"epa_descriptor": "Not Likely To Be Carcinogenic To Humans."}, "1"),
        ({"epa_descriptor": "Suggestive Evidence Of Carcinogenic Potential."}, "2"),
        ({"epa_descriptor": "Likely To Be Carcinogenic To Humans At High Doses; Not Likely At Low Doses."}, "3"),
    ],
)
def test_tier_rule(row: dict[str, object], expected: str) -> None:
    assert hazard_tier(row) == expected


def test_parse_codex_chlorothalonil() -> None:
    parsed = parse_codex_page(CHLOROTHALONIL_PAGE.read_text(encoding="utf-8"))
    assert parsed["adi_high"] == 0.02
    assert parsed["adi_year"] == 2009
    assert parsed["residue_def_compliance"].startswith("Chlorothalonil")


def test_adi_upper_bound_used() -> None:
    assert parse_adi_value("0-0.02 mg/kg bw") == 0.02


@pytest.mark.parametrize("text", ["ADI unnecessary", "ADI not specified"])
def test_not_specified(text: str) -> None:
    assert parse_adi_type(text) == "not_specified"
    assert select_adi(text, None, "other") == (None, "not_specified", "jmpr")


def test_ttc_surrogate() -> None:
    assert select_adi(None, None, "organophosphate") == (0.0003, "none", "ttc")
    assert select_adi(None, None, "carbamate") == (0.0003, "none", "ttc")
    assert select_adi(None, None, "other") == (0.0015, "none", "ttc")


def test_exact_eu_active_match(tmp_path: Path) -> None:
    namespace = runpy.run_path(str(ROOT / "src" / "05_hazard_adi.py"))
    source = tmp_path / "active.jsonl"
    source.write_text(
        json.dumps({
            "substance_name": "Acetamiprid",
            "as_cas_number": "135410-20-7",
            "substance_status": "Approved",
            "tox_value_adi": "0.025 mg/kg bw/day",
        }) + "\n",
        encoding="utf-8",
    )
    matches = namespace["_eu_active_matches"]({"acetamiprid"}, source)
    assert matches["acetamiprid"]["as_cas_number"] == "135410-20-7"


def test_source_identity_cas_precedes_name_and_conflicts_remain_unresolved() -> None:
    from mgp.hazard_sources import SourceRecord, match_source

    exact_cas = SourceRecord("official synonym", ("135410-20-7",), "row 2", {})
    exact_name = SourceRecord("Acetamiprid", ("30560-19-1",), "row 3", {})
    assert match_source("acetamiprid", "135410-20-7", [exact_name, exact_cas]) == (
        "exact_cas", [exact_cas]
    )
    assert match_source("acetamiprid", "135410-20-7", [exact_name]) == (
        "cas_conflict", [exact_name]
    )
    assert match_source("acetamiprid", "", [exact_name, exact_name]) == (
        "ambiguous", [exact_name, exact_name]
    )
    assert match_source("acetamiprid", "", []) == ("unmatched", [])


def test_clp_only_flags_nervous_system_for_repeated_exposure() -> None:
    from mgp.hazard_sources import clp_fields

    assert clp_fields("Carc. 2\nSTOT RE 2", "H351\nH373 (eyes, nervous system)") == {
        "clp_carc": "2", "clp_stot_re_ns": "yes",
    }
    assert clp_fields("STOT SE 1\nSTOT RE 2", "H370 (nervous system)\nH373 (liver)") == {}


def test_eu_mrl_link_variants_preserve_identical_substance_assessment() -> None:
    from mgp.hazard_sources import SourceRecord

    namespace = runpy.run_path(str(ROOT / "src" / "05_hazard_adi.py"))
    direct = SourceRecord("Glyphosate", ("1071-83-6",), "substance_id 811", {
        "tox_value_adi": "0.5 mg/kg bw/day", "pesticide_residue_linked": "Glyphosate",
    })
    other_mrl = SourceRecord("Glyphosate", ("1071-83-6",), "substance_id 811", {
        **direct.values, "pesticide_residue_linked": "Trimethyl-sulfonium cation",
    })
    alternate = SourceRecord("Alternate", ("1071-83-6",), "substance_id 1", {
        **direct.values, "tox_value_adi": "0.9 mg/kg bw/day",
    })
    status, candidates, selected = namespace["_match_rows"](
        "glyphosate", "1071-83-6", "eu_active_substances", [direct, other_mrl, alternate]
    )
    assert status == "exact_cas_name"
    assert candidates == [direct, other_mrl, alternate]
    assert selected.values["tox_value_adi"] == "0.5 mg/kg bw/day"


@pytest.mark.parametrize(
    ("descriptor", "tier"),
    [
        ("Group B--Probable Human Carcinogen.", 3),
        ("Group C--Possible Human Carcinogen.", 2),
        ("Group D--Not Classifiable As To Human Carcinogenicity.", 1),
        ("Group E--Evidence Of Non-Carcinogenicity For Humans.", 1),
    ],
)
def test_epa_legacy_group_descriptors(descriptor, tier):
    from mgp.hazard import hazard_tier

    assert hazard_tier({"epa_descriptor": descriptor}) == str(tier)
