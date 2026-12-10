"""Hazard tiers and JMPR/EU/TTC acceptable-daily-intake helpers."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Mapping


def _text(row: Mapping[str, object], key: str) -> str:
    value = row.get(key, "")
    if value is None:
        return ""
    return str(value).strip()


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().casefold() in {
        "1",
        "true",
        "yes",
        "y",
        "identified",
        "positive",
        "acetylcholinesterase inhibitor",
    }


def _category_set(value: object) -> set[str]:
    return {match.upper().replace(" ", "") for match in re.findall(r"\b(?:1[AB]|1|2A|2B|2|II|IA|IB)\b", str(value), re.I)}


def _epa_tier(value: str) -> int:
    normalized = " ".join(value.casefold().split())
    # Pre-2005 letter groups: A (human) and B (probable) sit with "likely";
    # C (possible) sits with "suggestive".
    if normalized.startswith(("carcinogenic", "likely to be carcinogenic", "group a", "group b")):
        return 3
    if normalized.startswith(("suggestive", "group c")):
        return 2
    return 0


def _has_any_assessed_value(row: Mapping[str, object]) -> bool:
    for field in (
        "clp_carc",
        "clp_muta",
        "clp_repr",
        "clp_stot_re_ns",
        "iarc_group",
        "epa_descriptor",
        "who_class",
        "eu_ed",
        "ache_inhibitor",
    ):
        if _text(row, field):
            return True
    try:
        return int(float(_text(row, "n_sources_assessed") or "0")) > 0
    except ValueError:
        return False


def hazard_tier(row: Mapping[str, object]) -> str:
    """Return the fixed study tier, with data-poor distinct from low hazard."""
    if not _has_any_assessed_value(row):
        return "data_poor"

    clp_carc = _category_set(_text(row, "clp_carc"))
    clp_muta = _category_set(_text(row, "clp_muta"))
    clp_repr = _category_set(_text(row, "clp_repr"))
    iarc = _category_set(_text(row, "iarc_group"))
    who = _category_set(_text(row, "who_class"))
    epa_tier = _epa_tier(_text(row, "epa_descriptor"))

    if (
        (clp_carc | clp_muta | clp_repr) & {"1A", "1B"}
        or iarc & {"1", "2A"}
        or who & {"IA", "IB"}
        or epa_tier == 3
        or _truthy(row.get("eu_ed", ""))
    ):
        return "3"

    clp_stot = _text(row, "clp_stot_re_ns")
    stot_flag = _truthy(clp_stot) or (
        "stot" in clp_stot.casefold()
        and ("nerv" in clp_stot.casefold() or _truthy(clp_stot))
    )
    if (
        "2" in clp_carc
        or "2" in clp_repr
        or "2B" in iarc
        or "II" in who
        or epa_tier == 2
        or stot_flag
        or _truthy(row.get("ache_inhibitor", ""))
    ):
        return "2"
    return "1"


class _VisibleText(HTMLParser):
    """Extract visible text with block boundaries, ignoring scripts/styles."""

    _BLOCKS = {
        "address",
        "article",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "h1",
        "h2",
        "h3",
        "li",
        "p",
        "section",
        "table",
        "td",
        "th",
        "tr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._ignored += 1
        elif not self._ignored and tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._ignored:
            self._ignored -= 1
        elif not self._ignored and tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def _visible_text(html: str) -> str:
    parser = _VisibleText()
    parser.feed(html)
    parser.close()
    return parser.text()


_NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:\d+(?:\.\d+)?|\.\d+)")


def parse_adi_value(text: str | float | int | None) -> float | None:
    """Parse an ADI and use the upper value when the source gives a range."""
    if text is None:
        return None
    source = str(text).strip()
    if not source or re.search(r"not\s+specified|unnecessary|not\s+necessary", source, re.I):
        return None
    values = [float(value) for value in _NUMBER.findall(source)]
    if not values:
        return None
    return max(values)


def parse_adi_type(text: str | float | int | None) -> str:
    """Classify an ADI value or its explicit no-ADI wording."""
    source = str(text or "").strip()
    normalized = source.casefold()
    if re.search(r"not\s+specified|unnecessary|not\s+necessary", normalized):
        return "not_specified"
    if "temporary" in normalized or "t-adi" in normalized or "tadi" in normalized:
        return "temporary"
    if "group adi" in normalized or "group" in normalized and parse_adi_value(source) is not None:
        return "group"
    if parse_adi_value(source) is not None:
        return "numeric"
    return "none"


def select_adi(
    jmpr: str | float | int | None,
    eu: str | float | int | None,
    chemical_class: str,
) -> tuple[float | None, str, str]:
    """Apply JMPR, then EU, then TTC; explicit JMPR non-specification wins."""
    jmpr_type = parse_adi_type(jmpr)
    if jmpr_type == "not_specified":
        return None, "not_specified", "jmpr"
    jmpr_value = parse_adi_value(jmpr)
    if jmpr_value is not None:
        return jmpr_value, jmpr_type, "jmpr"

    eu_type = parse_adi_type(eu)
    if eu_type == "not_specified":
        return None, "not_specified", "eu"
    eu_value = parse_adi_value(eu)
    if eu_value is not None:
        return eu_value, eu_type, "eu"

    normalized_class = chemical_class.strip().casefold().replace("-", " ")
    if normalized_class in {"organophosphate", "organophosphorus", "carbamate"}:
        return 0.0003, "none", "ttc"
    return 0.0015, "none", "ttc"


def _adi_from_page(text: str) -> tuple[str, int | None, str]:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.casefold().replace(" ", "") in {"adi/ptdi", "adi"}:
            value = ""
            notes = []
            for candidate in lines[index + 1 : index + 6]:
                if candidate.casefold().startswith(("residue definition", "contact the codex")):
                    break
                if not value and (
                    re.fullmatch(r"\s*\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*", candidate)
                    or parse_adi_type(candidate) in {"not_specified", "temporary"}
                ) and not re.fullmatch(r"(?:19|20)\d{2}", candidate):
                    value = candidate
                    continue
                if value and candidate != "mg/kg bw":
                    notes.append(candidate)
            note = " ".join(notes)
            year_match = re.search(r"\b(?:19|20)\d{2}\b", note)
            return value, int(year_match.group(0)) if year_match else None, note
    return "", None, ""


def _residue_definitions(text: str) -> tuple[str, str]:
    match = re.search(r"Residue definition:\s*(.*?)(?=Contact the Codex Secretariat|$)", text, re.I | re.S)
    if not match:
        return "", ""
    definition = re.sub(r"\s+", " ", match.group(1)).strip()
    marker = re.compile(
        r"For\s+(?:compliance\s+with\s+(?:the\s+)?MRL(?:\s+assessment)?|"
        r"estimation\s+of\s+dietary\s+(?:intake|exposure)|dietary\s+risk\s+assessment|"
        r"dietary\s+exposure\s+assessment)"
        r"[^:]*:\s*",
        re.I,
    )
    markers = list(marker.finditer(definition))
    compliance_match = next((item for item in markers if "compliance" in item.group(0).casefold()), None)
    intake_match = next((item for item in markers if item is not compliance_match), None)
    if compliance_match:
        compliance_end = next((item.start() for item in markers if item.start() > compliance_match.start()), len(definition))
        compliance = definition[compliance_match.end():compliance_end].strip(" .;")
        intake = ""
        if intake_match:
            intake_end = next((item.start() for item in markers if item.start() > intake_match.start()), len(definition))
            intake = definition[intake_match.end():intake_end].strip(" .;")
        return compliance, intake
    return definition, definition


def parse_codex_page(html: str) -> dict[str, object]:
    """Read the cached Codex detail page's JMPR ADI and plant residue definitions."""
    text = _visible_text(html)
    adi_value_text, adi_year, adi_note = _adi_from_page(text)
    adi_text = adi_value_text
    if adi_value_text:
        adi_text = f"{adi_value_text} mg/kg bw"
        if adi_year is not None:
            adi_text += f" ({adi_year})"
    compliance, intake = _residue_definitions(text)
    numeric_values = [float(value) for value in _NUMBER.findall(adi_value_text)]
    adi_type = parse_adi_type(adi_value_text)
    if adi_type == "numeric" and re.search(r"group ADI|alone or in combination", adi_note, re.I):
        adi_type = "group"
    if adi_type == "numeric" and re.search(r"temporary|\bt-?adi\b", adi_note, re.I):
        adi_type = "temporary"
    return {
        "adi_text": adi_text,
        "adi_low": min(numeric_values) if numeric_values else None,
        "adi_high": max(numeric_values) if numeric_values else None,
        "adi_year": adi_year,
        "adi_type": adi_type,
        "adi_note": adi_note,
        "residue_def_compliance": compliance,
        "residue_def_intake": intake,
    }
