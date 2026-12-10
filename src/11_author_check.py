"""Author check workbook: every crop-to-diet row, a seeded 10% of pesticide matches, and the top 20 limits.

Run from the repo root: python src/11_author_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp.benchmarks import fresh_basis_row  # noqa: E402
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
    if not status.startswith("exact"):
        return status.replace("_", " ")
    entries = json.loads(row["evidence"])
    texts = []
    for entry in entries[:3]:
        finding = "; ".join(str(entry[key]) for key in FINDINGS[source] if entry.get(key))
        texts.append(f"{str(entry.get('name', ''))[:70]}: {finding or 'listed'}")
    return " | ".join(texts) or status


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
    top = _read("outputs/p6_topsis.csv").head(20)
    codex = _read("data/study24/outputs/q4_codex.csv").set_index(["pesticide_key", "crop_key"])
    pages = _read("data/study24/data/codex_pages.csv").drop_duplicates("codex_name").set_index("codex_name")["url"]
    cxl = _read("data/study24/data/codex_cxl.csv").to_dict("records")
    rows = []
    for position, record in enumerate(top.itertuples(index=False), 1):
        key = (record.pesticide_key, record.crop_key)
        found = codex.loc[key] if key in codex.index else None
        from_codex = record.s1_source.startswith("codex")
        if found is not None and record.crop_key == "chilli":
            found = fresh_basis_row(found.to_dict(), cxl) or found
        name = found["codex_name"] if found is not None else ""
        rows.append({
            "Rank": position, "Pesticide": record.pesticide_key, "Crop": record.crop_key,
            "Limit used in the screen (mg/kg)": record.limit,
            "Where it came from": {"codex_commodity": "Codex limit for this crop",
                                   "codex_group": "Codex limit for the crop group",
                                   "eu": "EU limit", "none": "no limit; legal default"}[record.s1_source],
            "Codex entry": f"{name}: {found['cxl_commodity']}" if from_codex and found is not None else "",
            "Check it at": pages.get(name, "") if from_codex else
                           "https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/mrls",
        })
    return pd.DataFrame(rows)


def build() -> dict[str, pd.DataFrame]:
    census = _read("data/study24/outputs/census_pairs.csv")
    pairs = census[census["category"].eq("registered_no_mrl")]
    sheets = {
        "crops": _crops(pairs),
        "pesticides": _pesticides(sorted(pairs["pesticide_key"].unique())),
        "top20_limits": _top_limits(),
    }
    return {name: frame.assign(**{ANSWER: "", NOTE: ""}) for name, frame in sheets.items()}


GUIDE = [
    "Fill only the last two columns: Y if the row is right, N if it is not, and say why in Note.",
    "crops: do the survey items and the conversion factor make sense for this crop, and is the crop group right?",
    "pesticides: is each source entry the same substance as the pesticide (or truly absent where it says not found)?",
    "top20_limits: does the limit shown match the Codex or EU page for that pesticide and crop?",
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
    sheets = build()
    write(sheets)
    print({name: len(frame) for name, frame in sheets.items()}, OUT)


if __name__ == "__main__":
    main()
