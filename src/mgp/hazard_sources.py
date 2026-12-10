"""Extract source records and match pesticide identities without fuzzy joins."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path


@dataclass(frozen=True)
class SourceRecord:
    name: str
    cas: tuple[str, ...]
    locator: str
    values: dict[str, str]
    aliases: tuple[str, ...] = ()


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


@cache
def name_key(value: str) -> str:
    """Normalize case, whitespace and typography while preserving identity qualifiers."""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"\s*([,-])\s*", r"\1", clean(text))


def cas_numbers(value: object) -> tuple[str, ...]:
    """Read complete CAS Registry Numbers and reject bad check digits."""
    found = []
    for cas in re.findall(r"(?<!\d)\d{2,7}-\d{2}-\d(?!\d)", clean(value)):
        digits = cas.replace("-", "")
        checksum = sum(i * int(digit) for i, digit in enumerate(reversed(digits[:-1]), 1))
        if checksum % 10 == int(digits[-1]) and cas not in found:
            found.append(cas)
    return tuple(found)


def exact_names(key: str, records: Sequence[SourceRecord]) -> list[SourceRecord]:
    normalized = name_key(key)
    return [
        row for row in records
        if normalized in {name_key(name) for name in (row.name, *row.aliases)}
    ]


def match_source(
    key: str, cas: str, records: Sequence[SourceRecord], *, cas_only: bool = False,
) -> tuple[str, list[SourceRecord]]:
    by_cas = [row for row in records if cas and cas in row.cas]
    by_name = exact_names(key, records)
    if by_cas:
        return ("exact_cas" if len(by_cas) == 1 else "ambiguous"), by_cas
    if cas_only:
        if cas and any(row.cas for row in by_name):
            return "cas_conflict", by_name
        return ("cas_required" if by_name else "unmatched"), by_name
    if cas and any(row.cas for row in by_name):
        return "cas_conflict", by_name
    if by_name:
        return ("exact_name" if len(by_name) == 1 else "ambiguous"), by_name
    return "unmatched", []


def eu_records(path: Path) -> list[SourceRecord]:
    fields = (
        "as_cas_number", "substance_status", "tox_value_adi", "tox_source_adi",
        "classification_reg_1272", "pesticide_residue_linked",
    )
    rows: dict[tuple[str, ...], SourceRecord] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            raw = json.loads(line)
            name = clean(raw["substance_name"])
            locator = f"substance_id {raw.get('substance_id', '')}"
            values = {field: clean(raw.get(field)) for field in fields}
            identity = (locator, name, *values.values())
            rows[identity] = SourceRecord(name, cas_numbers(values["as_cas_number"]), locator, values)
    return list(rows.values())


def _workbook_rows(path: Path, sheet: str, header_row: int) -> Iterator[tuple[int, dict]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        cells = workbook[sheet].iter_rows(min_row=header_row, values_only=True)
        columns = next(cells)
        for row_num, values in enumerate(cells, header_row + 1):
            yield row_num, dict(zip(columns, values, strict=True))
    finally:
        workbook.close()


def clp_fields(categories: str, statements: str) -> dict[str, str]:
    flags = {}
    for prefix, field in (("Carc", "clp_carc"), ("Muta", "clp_muta"), ("Repr", "clp_repr")):
        codes = re.findall(rf"\b{prefix}\.\s*(1A|1B|2)\b", categories, re.I)
        if codes:
            flags[field] = "; ".join(sorted(set(codes)))
    if re.search(r"\bH37[23]\s*\([^)]*nervous system[^)]*\)", statements, re.I):
        flags["clp_stot_re_ns"] = "yes"
    return flags


def echa_clp_records(path: Path) -> list[SourceRecord]:
    rows = []
    for row_num, row in _workbook_rows(path, "ATP23", 3):
        name = clean(row["Chemical Name"])
        if not name:
            continue
        categories = clean(row["Hazard Class and Category Code(s)"])
        statements = clean(row["Classification Hazard Statement Code(s)"])
        # An explicit ISO label identifies the common name in a long chemical entry.
        iso_names = tuple(match.strip() for match in re.findall(r"(?:^|;)\s*([^;]+?)\s*\(ISO\)", name, re.I))
        rows.append(SourceRecord(
            name, cas_numbers(row["CAS No"]), f"ATP23 row {row_num}; index {row['Index No']}",
            {"categories": categories, "statements": statements, "applies": clean(row["In application"]),
             **clp_fields(categories, statements)}, iso_names,
        ))
    return rows


def echa_ed_records(path: Path) -> list[SourceRecord]:
    rows = []
    for row_num, row in _workbook_rows(path, "List_results", 1):
        name = clean(row["Substance name"])
        outcomes = {item.strip().casefold() for item in str(row["Outcome(s)"] or "").splitlines()}
        stage = clean(row["Current stage"])
        flag = ""
        if stage == "ED assessment conclusion":
            if outcomes & {"ed for human health", "ed for environment"}:
                flag = "yes"
            elif outcomes and all(item.startswith("conclusive data - no ed") for item in outcomes):
                flag = "no"
        rows.append(SourceRecord(name, cas_numbers(row["CAS number"]), f"List_results row {row_num}", {
            "stage": stage, "date": clean(row["Current stage date"]),
            "outcomes": clean(row["Outcome(s)"]), "eu_ed": flag,
        }))
    return rows


def iarc_records(path: Path) -> list[SourceRecord]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [
            SourceRecord(row["Agent"], cas_numbers(row["CAS No."]), f"CSV row {number}", {
                "iarc_group": row["Group"], "volume": row["Volume"], "evaluated": row["Evaluation year"],
            })
            for number, row in enumerate(csv.DictReader(stream), 2)
        ]


def who_records(path: Path) -> list[SourceRecord]:
    import fitz

    rows = []
    used: set[tuple[str, str]] = set()
    page_ranges = ((25, 26, "Ia"), (27, 29, "Ib"), (31, 43, "II"), (45, 51, "III"), (53, 62, "U"))
    with fitz.open(path) as pdf:
        for first, last, class_code in page_ranges:
            for number in range(first, last + 1):
                for _, _, _, _, text, *_ in pdf[number - 1].get_text("blocks"):
                    lines = text.splitlines()
                    if len(lines) < 2 or not re.fullmatch(r"\d{2,7}-\d{2}-\d\s*\x03?", lines[1]):
                        continue
                    cas = cas_numbers(lines[1])
                    name = re.sub(r"\s*\[[^]]+\]\s*$", "", lines[0]).strip()
                    rows.append(SourceRecord(name, cas, f"PDF p. {number}", {"who_class": class_code}))
                    used.update((value, class_code) for value in cas)
        for number in range(76, 84):
            for cas, class_code, printed in re.findall(
                r"(\d{2,7}-\d{2}-\d)\s+(Ia|Ib|III|II|U|O|FM)\s+(\d{2}(?:,\s*\d{2})*)",
                pdf[number - 1].get_text(),
            ):
                if (cas, class_code) not in used and cas_numbers(cas):
                    rows.append(SourceRecord("", (cas,), f"PDF p. {number}; printed table p. {printed}", {
                        "who_class": class_code,
                    }))
                    used.add((cas, class_code))
    return rows


def epa_records(path: Path) -> list[SourceRecord]:
    import pdfplumber

    rows = []
    with pdfplumber.open(path, pages=list(range(13, 30))) as pdf:
        for page in pdf.pages:
            table = page.extract_table()
            if not table or table[0][:2] != ["CHEMICAL", "CAS NO."]:
                raise ValueError(f"EPA cancer table header missing on PDF page {page.page_number}")
            for row_num, (name, cas, pc_code, description, date) in enumerate(table[1:], 2):
                rows.append(SourceRecord(clean(name), cas_numbers(cas), f"PDF p. {page.page_number}, table row {row_num}", {
                    "epa_descriptor": clean(description), "pc_code": clean(pc_code), "report_date": clean(date),
                }))
    return rows


def irac_records(path: Path) -> list[SourceRecord]:
    import fitz

    with fitz.open(path) as pdf:
        text = pdf[7].get_text()
    groups = re.search(r"\b1A\s+Carbamates\s+(.*?)\b1B\s+Organophosphates\s+(.*?)\n2\s+GABA", text, re.S)
    if not groups:
        raise ValueError("IRAC groups 1A and 1B missing from PDF page 8")
    rows = []
    for code, names in zip(("1A", "1B"), groups.groups(), strict=True):
        names = re.sub(r"-\s*\n\s*", "-", names)
        for value in names.split(","):
            name, *aliases = (clean(item) for item in value.split("/"))
            rows.append(SourceRecord(name, (), f"PDF p. 8, group {code}", {"irac_group": code}, tuple(aliases)))
    return rows
