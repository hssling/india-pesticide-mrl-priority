"""Read ADIs from the WHO JMPR pesticide residue database."""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pandas as pd

_NOT_ESTABLISHED = re.compile(
    r"insufficient[^.]*(?:establish|HBGV|ADI)|(?:could not|not possible to|unable to)[^.]*"
    r"(?:establish|allocate)[^.]*(?:ADI|HBGV)|no ADI|ADI[^.]*withdr|withdr[^.]*ADI",
    re.I,
)
_NOT_SPECIFIED = re.compile(r"not specified|unnecessary|not necessary", re.I)


class _Evaluations(HTMLParser):
    """Collect the cell text of the evaluations table, row by row."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._inside = False
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._inside = dict(attrs).get("id") == "evaluations"
        elif self._inside and tag == "tr":
            self.rows.append([])
        elif self._inside and tag == "td" and self.rows:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag == "table":
            self._inside = False
        elif tag == "td" and self._cell is not None:
            self.rows[-1].append(" ".join("".join(self._cell).split()))
            self._cell = None


def parse_jmpr_page(html: str) -> dict[str, object]:
    """Return the position of the latest evaluation that says anything on the ADI."""
    parser = _Evaluations()
    parser.feed(html)
    parser.close()
    rows = [row for row in parser.rows if len(row) >= 4 and re.match(r"(?:19|20)\d{2}", row[0])]
    for row in sorted(rows, key=lambda item: int(item[0][:4]), reverse=True):
        year, adi, comment = int(row[0][:4]), re.sub(r"\([^)]*\)", " ", row[1]), row[3]
        numbers = [float(value) for value in re.findall(r"\d+(?:\.\d+)?", adi)]
        found = {"adi_mg_kg_bw": None, "adi_year": year, "note": comment}
        # "Not necessary because no residue reaches food" says nothing about toxicity.
        if _NOT_SPECIFIED.search(adi) and re.search(r"no residue", comment, re.I):
            return {**found, "adi_type": "not_established"}
        if _NOT_SPECIFIED.search(adi):
            return {**found, "adi_type": "not_specified"}
        if numbers:
            temporary = re.search(r"temporary|\bt-?adi\b", f"{row[1]} {comment}", re.I)
            return {**found, "adi_mg_kg_bw": max(numbers),
                    "adi_type": "temporary" if temporary else "numeric"}
        if _NOT_ESTABLISHED.search(comment):
            return {**found, "adi_type": "not_established"}
        if re.search(r"ADI", comment) and _NOT_SPECIFIED.search(comment):
            return {**found, "adi_type": "not_specified"}
    return {"adi_mg_kg_bw": None, "adi_year": None, "adi_type": "none", "note": ""}


def apply_jmpr_database(codex: pd.DataFrame, database: list[dict]) -> pd.DataFrame:
    """Prefer the database over Codex pages for single-compound ADIs.

    Codex group ADIs are kept, because they also define which members are
    summed. Where the latest evaluation set no ADI, the Codex figure is dropped
    so the EU value or the surrogate threshold applies.
    """
    rows = {row["pesticide_keys"]: row for row in codex.to_dict("records")}
    for record in database:
        key, kind = record["pesticide_key"], record["adi_type"]
        if rows.get(key, {}).get("adi_type") == "group" or kind == "none":
            continue
        if kind == "not_established":
            rows.pop(key, None)
            continue
        amount = None if kind == "not_specified" else float(record["adi_mg_kg_bw"])
        previous = rows.get(key, {})
        rows[key] = {
            "residue_def_key": previous.get("residue_def_key", key),
            "pesticide_keys": key,
            "adi_mg_kg_bw": amount,
            "adi_type": kind,
            "adi_source": "jmpr",
            "adi_year": int(record["adi_year"]),
            "residue_definition_text": previous.get("residue_definition_text", ""),
        }
    # Compounds evaluated under one JMPR entry share one summed definition.
    names: dict[str, list[str]] = {}
    for record in database:
        if record.get("jmpr_name") and record["pesticide_key"] in rows:
            names.setdefault(record["jmpr_name"], []).append(record["pesticide_key"])
    for name, keys in names.items():
        if len(keys) > 1:
            shared = " ".join(re.sub(r"[^a-z0-9]+", " ", name.casefold()).split())
            for key in keys:
                rows[key].update(residue_def_key=shared, adi_type="group",
                                 residue_definition_text=name)
    return pd.DataFrame(rows.values(), columns=codex.columns)
