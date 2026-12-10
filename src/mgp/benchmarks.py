"""S1 Codex/EU limits and residue-definition comparisons."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping


def _get(row: Mapping[str, object] | None, *names: str) -> str:
    if row is None:
        return ""
    for name in names:
        value = row.get(name, "")
        if value is not None and str(value).strip().casefold() not in {"", "nan", "none"}:
            return str(value).strip()
    return ""


def parse_eu_mrl(value: object) -> tuple[float | None, bool]:
    """Parse an EU MRL; an asterisk denotes the LOQ and is not a usable limit."""
    text = str(value or "").strip().replace(",", ".")
    loq = "*" in text
    if not text or loq or text.casefold() in {
        "-", "n/a", "na", "none", "not applicable", "no mrl required", "not required"
    }:
        return None, loq
    match = re.fullmatch(r"(?:<\s*)?(\d+(?:\.\d+)?|\.\d+)", text)
    if not match:
        raise ValueError(f"unrecognized EU MRL value: {value!r}")
    value_float = float(match.group(1))
    if not math.isfinite(value_float) or value_float < 0:
        raise ValueError(f"invalid EU MRL value: {value!r}")
    return value_float, False


def pick_s1(
    codex_row: Mapping[str, object] | None,
    eu_row: Mapping[str, object] | None,
) -> tuple[float | None, str]:
    """Prefer specific Codex commodity, then Codex group, then an EU MRL."""
    level = _get(codex_row, "cxl_level", "level").casefold()
    codex_value = _get(codex_row, "cxl_mrl", "mrl", "limit")
    if level in {"commodity", "group", "subgroup"} and codex_value:
        limit, _ = parse_eu_mrl(codex_value)
        if limit is not None:
            return limit, "codex_commodity" if level == "commodity" else "codex_group"

    eu_value = _get(eu_row, "mrl", "eu_mrl", "limit")
    limit, loq = parse_eu_mrl(eu_value)
    if limit is not None:
        return limit, "eu"
    return None, "none"


def _compound_set(definition: str) -> set[str]:
    text = str(definition or "").strip()
    text = re.sub(r"^(?:FSSAI residue definition\s+)?names\s+", "", text, flags=re.I)
    if ":" in text:
        text = text.split(":", 1)[1]
    text = re.split(r"\.\s+", text, maxsplit=1)[0]
    text = re.sub(r"\(\s*sum of\s+(?:cis\s+and\s+trans|all)\s+isomers\s*\)", " ", text, flags=re.I)
    text = re.split(r"\bexpressed as\b|\bthe residue is\b|\bthe residue definition\b|\bthis definition applies\b|\bused also as\b", text, maxsplit=1, flags=re.I)[0]
    text = re.sub(r"\b(?:fat[- ]soluble|not fat[- ]soluble|free and conjugated|including|sum of all isomers)\b", " ", text, flags=re.I)
    text = re.sub(r"\bsum of\b", " ", text, flags=re.I)
    text = re.sub(r"\([^)]*\)", " ", text)
    chunks = re.split(r"\s*(?:\+|;|,|\band\b)\s*", text, flags=re.I)
    compounds: set[str] = set()
    for chunk in chunks:
        value = re.sub(r"[^a-z0-9]+", " ", chunk.casefold()).strip()
        value = re.sub(r"\b(?:hydrochloride|sodium|potassium|sulfate|sulphate|ester)\b", " ", value)
        value = re.sub(r"\s+", " ", value).strip()
        value = re.sub(r"^(?:the|for|plant|animal|commodities|commodity|residue|definition|mrl|dietary|assessment|risk)\s+", "", value)
        if value:
            compounds.add(value)
    return compounds


def definition_differs(codex_def: str, fssai_def: str) -> bool:
    """Compare named residues after basic salt/ester and wording normalization."""
    codex = _compound_set(codex_def)
    fssai = _compound_set(fssai_def)
    if not codex or not fssai:
        return False
    if str(fssai_def or "").strip().casefold() == "parent":
        # Study 24's documented fallback is a parent-only FSSAI definition.
        # A single named Codex residue may be a synonymous parent; flag only
        # explicit additional Codex components as a definition difference.
        return len(codex) > 1
    return codex != fssai


# Codex pepper limits that apply to fresh fruit, most specific first.
_FRESH_PEPPERS = (
    ("Peppers chili", "commodity"),
    ("Peppers (subgroup)", "group"),
    ("Fruiting vegetables, other than cucurbits (group)", "group"),
)


def fresh_basis_row(
    codex_row: Mapping[str, object], cxl_rows: list[Mapping[str, object]],
) -> dict | None:
    """Swap a dried-chilli limit for the fresh-pepper limit of the same pesticide.

    Consumption is counted as fresh chilli, and Codex dried-chilli limits are
    about ten times the fresh ones. Returns None when no fresh limit exists.
    """
    if "dried" not in _get(codex_row, "cxl_commodity").casefold():
        return dict(codex_row)
    if "pepper" not in _get(codex_row, "cxl_commodity").casefold():
        return dict(codex_row)
    name = _get(codex_row, "codex_name")
    for commodity, level in _FRESH_PEPPERS:
        for row in cxl_rows:
            if (
                _get(row, "codex_name") == name
                and _get(row, "commodity") == commodity
                and not re.search(r"except[^.]*chil", _get(row, "notes"), re.I)
            ):
                return {**codex_row, "cxl_level": level, "cxl_mrl": _get(row, "mrl"),
                        "cxl_commodity": commodity}
    return None


# Households eat milled rice; consumption is carried as paddy. A limit set for milled (or husked) rice applies
# to the milled weight, which is 0.66 of the paddy weight (FAO Technical Conversion Factors, India, p. 375).
MILLED_PER_PADDY = 0.66


def rice_basis_row(codex_row: Mapping[str, object], cxl_rows: list[Mapping[str, object]]) -> dict:
    """Take the Codex limit for the rice households eat: polished, else husked, else the paddy limit.

    Applying a husked-rice limit to polished rice overstates the residue, because polishing removes bran.
    """
    name = _get(codex_row, "codex_name")
    for commodity in ("Rice, polished", "Rice, husked"):
        for row in cxl_rows:
            if name and _get(row, "codex_name") == name and _get(row, "commodity") == commodity:
                return {**codex_row, "cxl_level": "commodity", "cxl_mrl": _get(row, "mrl"),
                        "cxl_commodity": commodity, "basis_factor": MILLED_PER_PADDY}
    return {**codex_row, "basis_factor": 1.0}


def eu_definition_differs(residue_name: str, pesticide_key: str, fssai_def: str = "parent") -> bool:
    """Whether the EU residue definition differs materially from FSSAI's.

    Compares the compounds named before the first bracket with the pesticide
    and anything FSSAI sums with it, and whether each side names metabolites.
    Isomer and salt wording is not a material difference.
    """
    def name(value: str) -> str:
        text = re.sub(r"[^a-z0-9]+", " ", str(value).casefold())
        text = re.sub(r"\b(?:chloride|hydrochloride|sodium|potassium|sulfate|sulphate)\b", " ", text)
        return " ".join(text.split())

    eu_names = {name(part) for part in str(residue_name).split(" (")[0].split(" and ")}
    summed = re.findall(r"sum with ([^,()]+)", str(fssai_def), re.I)
    fssai_names = {name(part) for part in [pesticide_key, *summed]}
    metabolites = [
        "metabolite" in str(value).casefold() for value in (residue_name, fssai_def)
    ]
    return eu_names != fssai_names or metabolites[0] != metabolites[1]
