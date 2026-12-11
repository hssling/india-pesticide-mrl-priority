"""Author check workbook: every crop-to-diet row, a seeded 10% of pesticide matches, and the top 20 limits.

Run from the repo root: python src/11_author_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp.consumption import allocate_coarse_grains, build_crop_consumption  # noqa: E402
from mgp.runs import crop_totals  # noqa: E402

SEED = 20261210
OUT = ROOT / "data_local" / "author" / "author_check_25.xlsx"
ANSWER, NOTE = "Correct (Y/N)", "Note"
SOURCES = {
    "eu_active_substances": "EU active substances", "echa_annex_vi": "EU CLP classification",
    "iarc_list": "IARC", "epa_carc": "US EPA cancer", "who_hazard_2019": "WHO hazard class",
    "echa_ed_list": "ECHA endocrine list", "irac_moa": "IRAC mode of action", "identity_cas": "CAS identity",
}
FINDINGS = {
    "eu_active_substances": ("substance_status", "tox_value_adi"), "echa_annex_vi": ("categories",),
    "iarc_list": ("iarc_group",), "epa_carc": ("epa_descriptor",), "who_hazard_2019": ("who_class",),
    "echa_ed_list": ("stage",), "irac_moa": ("irac_group",),
}


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(ROOT / name, dtype=str, keep_default_na=False)


def _cell(source: str, row: pd.Series) -> str:
    status = row["match_status"]
    if status == "unmatched":
        return "not found"
    if source == "identity_cas":
        return status
    if status != "curated" and not status.startswith("exact"):
        return status.replace("_", " ")
    entries = json.loads(row["evidence"])
    texts = []
    for entry in entries[:3]:
        finding = "; ".join(str(entry[key]) for key in FINDINGS[source] if entry.get(key))
        texts.append(f"{str(entry.get('name', ''))[:70]}: {finding or 'listed'}")
    return " | ".join(dict.fromkeys(texts)) or status


def _crops(pairs: pd.DataFrame) -> pd.DataFrame:
    mapping = _read("data/crop_diet_map.csv").set_index("crop_key")
    groups = _read("data/codex_crop_groups.csv").set_index("crop_key")
    items = _read("data/hces_items.csv").set_index("item_code")["item_name"]
    consumption = build_crop_consumption(allocate_coarse_grains(_read("outputs/hces_state_item.csv")),
                                         _read("data/crop_diet_map.csv"))
    totals = crop_totals(consumption)  # each crop's share of a basket that several crops use
    national = totals[totals["domain"].eq("national")].set_index("crop_key")["g_day"]
    count = pairs.groupby("crop_key").size()
    rows = []
    for crop in sorted(count.index):
        record = mapping.loc[crop]
        codes = [code.zfill(3) for code in record["hces_item_codes"].split(";") if code]
        group = groups.loc[crop] if crop in groups.index else None
        rows.append({
            "Crop": crop,
            "Survey items counted for this crop": "\n".join(f"{code} {items.get(code, '')}" for code in codes)
                                                  or "none",
            "Conversion factor(s)": record["raw_factor"],
            "Match type": record["status"],
            "How it was matched": record["note"],
            "All-India g per person per day": round(float(national.get(crop, 0.0)), 2),
            "Codex crop group": f"{group['codex_group']} ({group['codex_index_name']})" if group is not None else "none",
            "Uses without an Indian limit": int(count[crop]),
        })
    return pd.DataFrame(rows)


def _pesticides(keys: list[str]) -> pd.DataFrame:
    ids = _read("data/pesticide_ids.csv").set_index("pesticide_key")
    matches = _read("data/pesticide_source_matches.csv").set_index(["pesticide_key", "source_id"])
    profile = _read("outputs/p1_hazard_profile.csv").set_index("pesticide_key")
    sample = sorted(pd.Series(keys).sample(n=round(0.1 * len(keys)), random_state=SEED))
    rows = []
    for key in sample:
        row = {"Pesticide": key, "CAS number": ids.at[key, "cas"] or "none", "EU name": ids.at[key, "eu_name"] or "none"}
        row.update({label: _cell(source, matches.loc[(key, source)]) for source, label in SOURCES.items()})
        tier = profile.at[key, "tier"]
        row["Hazard tier given"] = "data-poor" if tier == "data_poor" else tier
        adi = profile.at[key, "adi_mg_kg_bw"]
        row["ADI used (mg/kg bw/day)"] = f"{adi} ({profile.at[key, 'adi_source'].upper()})" if adi else "none"
        rows.append(row)
    return pd.DataFrame(rows)


def _top_limits() -> pd.DataFrame:
    """The 20 highest-ranked uses with the limit as published, not the paddy-equivalent used in the arithmetic."""
    top = _read("outputs/p6_topsis.csv").head(20)
    bench = _read("data/benchmarks.csv").set_index(["pesticide_key", "crop_key"])
    codex = _read("data/study24/outputs/q4_codex.csv").set_index(["pesticide_key", "crop_key"])
    pages = _read("data/study24/data/codex_pages.csv").drop_duplicates("codex_name").set_index("codex_name")["url"]
    rows = []
    for position, record in enumerate(top.itertuples(index=False), 1):
        key = (record.pesticide_key, record.crop_key)
        from_codex = record.s1_source.startswith("codex")
        name = codex.at[key, "codex_name"] if from_codex else ""
        published = record.limit if record.s1_source == "none" else bench.at[key, "s1_limit"]
        rows.append({
            "Rank": position, "Pesticide": record.pesticide_key, "Crop": record.crop_key,
            "Published limit (mg/kg)": float(published),
            "Applied to paddy-equivalent weight (mg/kg)": round(float(record.limit), 4),
            "Where it came from": {"codex_commodity": "Codex limit for this crop",
                                   "codex_group": "Codex limit for the crop group",
                                   "eu": "EU limit", "none": "no limit; legal default"}[record.s1_source],
            "Codex entry": f"{name}: {bench.at[key, 's1_commodity']}" if from_codex else "",
            "Check it at": pages.get(name, "") if from_codex else
                           "https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/mrls",
        })
    return pd.DataFrame(rows)


def build_recheck(old: Path) -> dict[str, pd.DataFrame]:
    """Only what the author has not already confirmed: changed pesticide rows and the new top 20."""
    sheets = build()
    book = load_workbook(old, read_only=True, data_only=True)
    cells = list(book["pesticides"].iter_rows(values_only=True))
    book.close()
    before = {row[0]: dict(zip(cells[0], row)) for row in cells[1:]}
    text = lambda value: "" if value is None else str(value)  # noqa: E731
    changed = []
    for row in sheets["pesticides"].to_dict("records"):
        was = before.get(row["Pesticide"], {})
        notes = [f"{column}: was {text(was.get(column)) or 'blank'}" for column in row
                 if column not in (ANSWER, NOTE) and text(was.get(column)) != text(row[column])]
        if notes:
            changed.append({**{k: v for k, v in row.items() if k not in (ANSWER, NOTE)},
                            "What changed": "; ".join(notes), ANSWER: "", NOTE: ""})
    columns = [*[c for c in sheets["pesticides"].columns if c not in (ANSWER, NOTE)], "What changed", ANSWER, NOTE]
    return {"changed_pesticides": pd.DataFrame(changed, columns=columns), "top20_limits": sheets["top20_limits"]}


def build() -> dict[str, pd.DataFrame]:
    census = _read("data/study24/outputs/census_pairs.csv")
    pairs = census[census["category"].eq("registered_no_mrl")]
    sheets = {
        "crops": _crops(pairs),
        "pesticides": _pesticides(sorted(pairs["pesticide_key"].unique())),
        "top20_limits": _top_limits(),
    }
    return {name: frame.assign(**{ANSWER: "", NOTE: ""}) for name, frame in sheets.items()}


def summarise(paths: list[Path]) -> pd.DataFrame:
    """Count the author's marks in filled workbooks, without changing them."""
    rows = []
    for path in paths:
        book = load_workbook(path, read_only=True, data_only=True)
        for sheet in book.worksheets:
            cells = list(sheet.iter_rows(values_only=True))
            if sheet.title == "read_me" or not cells or ANSWER not in cells[0]:
                continue
            marks = [str(row[cells[0].index(ANSWER)] or "").strip().upper() for row in cells[1:]]
            rows.append({"workbook": path.stem, "sheet": sheet.title, "rows": len(marks),
                         "yes": marks.count("Y"), "no": marks.count("N"), "blank": marks.count("")})
        book.close()
    return pd.DataFrame(rows)


GUIDE = [
    "Fill only the last two columns: Y if the row is right, N if it is not, and say why in Note.",
    "crops: do the survey items and the conversion factor make sense for this crop, and is the crop group right?",
    "pesticides: is each source entry the same substance as the pesticide (or truly absent where it says not found)?",
    "top20_limits: does the limit shown match the Codex or EU page for that pesticide and the commodity named?",
    "changed_pesticides (recheck only): the row changed after name matching was corrected; is it right now?",
]


def write(sheets: dict[str, pd.DataFrame], path: Path = OUT) -> None:
    if path.exists():
        raise FileExistsError(f"{path} exists; it may hold the author's marks")
    path.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    first = book.active
    first.title = "read_me"
    for line in GUIDE:
        first.append([line])
    first.column_dimensions["A"].width = 110
    for name, frame in sheets.items():
        sheet = book.create_sheet(name)
        sheet.append(list(frame.columns))
        for row in frame.itertuples(index=False):
            sheet.append(list(row))
        sheet.freeze_panes = "B2"
        for index, column in enumerate(frame.columns, 1):
            letter = sheet.cell(1, index).column_letter
            longest = max([len(column), *(len(str(v).split("\n")[0]) for v in frame[column])])
            sheet.column_dimensions[letter].width = min(max(longest + 2, 12), 42)
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        marks = sheet.cell(1, len(frame.columns) - 1).column_letter
        rule = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
        sheet.add_data_validation(rule)
        rule.add(f"{marks}2:{marks}{len(frame) + 1}")
        for r in range(2, len(frame) + 2):
            for c in (len(frame.columns) - 1, len(frame.columns)):
                sheet.cell(r, c).fill = PatternFill("solid", fgColor="FFF2CC")
    book.save(path)


def main() -> None:
    """First run writes the full check; once that exists, only the recheck (a new file, never an overwrite)."""
    if "--summarise" in sys.argv:
        counted = summarise([OUT, OUT.with_name("author_check_25b.xlsx")])
        counted.to_csv(ROOT / "data" / "author_check_summary.csv", index=False, lineterminator="\n")
        print(counted.to_string(index=False))
        return
    path = OUT.with_name("author_check_25b.xlsx") if OUT.exists() else OUT
    sheets = build_recheck(OUT) if OUT.exists() else build()
    write(sheets, path)
    print({name: len(frame) for name, frame in sheets.items()}, path)


if __name__ == "__main__":
    main()
