"""Build the Level 05 item dictionary and compare two questionnaire extractions."""

import argparse
from pathlib import Path
import re
import sys

import pandas as pd
import pdfplumber
import pymupdf
from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgp.hces import ITEM_COLUMNS  # noqa: E402


SECTION_HEADING = re.compile(r"Section\s*([56]\.\d)\s*:.*?last\s+(30|7)\s+days", re.I)
PRINTED_UNIT = re.compile(r"\((gm|litre|no\.)\)", re.I)
DROPDOWN_ITEM = re.compile(r"\([ivx]+\)\s*(.+?)\s*\((\d{3})\)")
QUESTIONNAIRE = (
    "MoSPI HCES 2023-24 Volume II, FDQ "
    "https://microdata.gov.in/nada/index.php/catalog/237/download/3947"
)
DENSITIES = (
    "FAO/INFOODS Density Database v2 "
    "https://www.fao.org/fileadmin/templates/food_composition/documents/density_DB_v2_0_01.pdf"
)
USDA = "USDA FoodData Central https://fdc.nal.usda.gov/food-details/"
# Reference portion masses and densities where HCES records a count or volume.
CONVERSIONS = {
    "011": (1.029, f"{DENSITIES}, sugar-sweetened orange soda proxy"),
    "160": (1.03, f"{DENSITIES}, whole milk proxy"),
    "190": (0.050, f"{USDA}171287/nutrients, edible portion of one large egg"),
    "216": (0.058, f"{USDA}167746/nutrients, one lemon without peel"),
    "220": (0.118, f"{USDA}173944/nutrients, edible portion of one medium banana"),
    "223": (0.905, f"{USDA}169124/nutrients, edible portion of one pineapple"),
    "224": (0.397, f"{USDA}170169/nutrients, raw meat from one medium coconut"),
    "225": (
        0.310,
        "Appaiah et al., Table 1 https://pmc.ncbi.nlm.nih.gov/articles/PMC4519453/, "
        "mean water mass from two tender coconut stages",
    ),
    "228": (0.131, f"{USDA}169097/nutrients, edible portion of one orange as group proxy"),
    "270": (0.237, f"{USDA}173227/nutrients, standard 8 fl oz cup of brewed tea"),
    "272": (0.237, f"{USDA}171890/nutrients, standard 8 fl oz cup of brewed coffee"),
    "274": (1.0, "Water at approximately 1 kg/L"),
    "275": (1.0, f"{DENSITIES}, water-density proxy for mixed bottled/canned drinks"),
}
# These subtotals have no quantity in Level 05. The fresh-fruit menu parent
# has a quantity field but its options use both mass and counts.
NO_MASS_FACTOR = {
    "093": "Dropdown parent includes fruit in kilograms and pineapple by count",
    **dict.fromkeys(
        ["169", "199", "219", "239", "279"],
        "Mixed-unit subtotal has no quantity in Level 05",
    ),
}


def layout_sections(layout: Path) -> set[str]:
    """Read the Level 05 section references for item codes and total quantities."""
    book = load_workbook(layout, read_only=True, data_only=True)
    try:
        rows = list(book.active.values)
    finally:
        book.close()
    start = next(i for i, row in enumerate(rows) if "FDQ LEVEL - 05" in str(row[1]))
    end = next(i for i, row in enumerate(rows) if i > start and "FDQ LEVEL - 06" in str(row[1]))
    level = rows[start:end]
    sections = [set(row[2].split("/")) for row in level
                if str(row[1]).strip().startswith(("Item Code", "Total Consumption--Quantity"))]
    if len(sections) != 2 or sections[0] != sections[1]:
        raise ValueError("Level 05 layout disagrees on the scope of item codes and quantities")
    return sections[0]


def _row(code: str, name: str, section: str, days: int, page: int) -> dict:
    name = re.sub(r"(?<=\w)&\s+(?=\w)", " & ", " ".join(name.split()))
    name = name.replace("sub- total", "sub-total")
    unit = PRINTED_UNIT.search(name)
    return {
        "item_code": code,
        "item_name": name,
        "section": section,
        "recall_days": days,
        "unit_printed": unit.group(1).lower() if unit else "",
        "questionnaire_page": page,
    }


def _extract_primary(questionnaire: Path, sections: set[str]) -> list[dict]:
    """Extract ruled cells with pdfplumber and parse numbered dropdown notes."""
    records = []
    section = None
    with pdfplumber.open(questionnaire) as source:
        for index, page in enumerate(source.pages, start=1):
            text = " ".join(page.extract_text().split())
            heading = SECTION_HEADING.search(text)
            if heading and heading[1] in sections:
                section, days = heading[1], int(heading[2])
                for table in page.extract_tables():
                    for row in table:
                        if len(row) > 1 and re.fullmatch(r"\d{3}", row[1] or ""):
                            records.append(_row(row[1], row[0], section, days, index))
            if section and "Drop Down Menu" in text and (heading or section == "5.1"):
                notes = text.split("Drop Down Menu", 1)[1].split("[Instruction to enumerator", 1)[0]
                for name, code in DROPDOWN_ITEM.findall(notes):
                    records.append(_row(code, name, section, days, index))
            if section == "6.8":
                break
    return records


def _extract_second(questionnaire: Path, sections: set[str]) -> list[dict]:
    """Extract tables with MuPDF and transcribe dropdown notes from the printed pages."""
    records = []
    with pymupdf.open(questionnaire) as source:
        for index, page in enumerate(source, start=1):
            heading = SECTION_HEADING.search(" ".join(page.get_text().split()))
            if not heading or heading[1] not in sections:
                continue
            section, days = heading[1], int(heading[2])
            for table in page.find_tables().tables:
                if table.col_count > 2:
                    for name, code, *_ in table.extract():
                        if code and code.isdigit() and len(code) == 3:
                            records.append(_row(code, name, section, days, index))
            if section == "6.8":
                break

    grains = ["jowar", "bajra", "maize", "barley", "ragi", "small millets"]
    for codes in [
        ["055", "056", "057", "058", "059", "060"],
        ["115", "116", "117", "118", "121", "120"],
        ["063", "064", "065", "066", "067", "068"],
    ]:
        for code, grain in zip(codes, grains, strict=True):
            records.append(_row(code, f"{grain} & its products", "5.1", 30, 25))
    dropdowns = {
        "6.1": (28, {"006": "lassi", "007": "butter milk", "167": "others"}),
        "6.3": (30, {
            "235": "litchi", "233": "pears/nashpati", "227": "singara", "221": "jackfruit",
            "234": "berries", "223": "pineapple (no.)", "238": "others",
        }),
        "6.4": (31, {"008": "apricot", "010": "dry fig: anjeer", "247": "others"}),
        "6.6": (33, {"180": "vanaspati, margarine", "185": "others"}),
    }
    for section, (page, options) in dropdowns.items():
        for code, name in options.items():
            records.append(_row(code, name, section, 7, page))
    return records


# When extraction differs, cite the printed cell or note and record the adjudication.
RECONCILIATIONS = {
    "121": "PDF page 25, note 6. The printed label joins ragi and the ampersand",
}


def _compare(primary: pd.DataFrame, second: pd.DataFrame) -> pd.DataFrame:
    check = primary.merge(
        second, on="item_code", how="outer", suffixes=("_build1", "_build2"),
        validate="one_to_one", indicator=True,
    )
    agree = check["_merge"].eq("both")
    for column in primary.columns.drop("item_code"):
        agree &= check[f"{column}_build1"].eq(check[f"{column}_build2"])
    unverified = check.loc[~agree & ~check["item_code"].isin(RECONCILIATIONS), "item_code"]
    if len(unverified):
        raise ValueError(f"Review the printed questionnaire for item build differences: {unverified.tolist()}")
    check["resolution"] = check["item_code"].map(RECONCILIATIONS).where(
        ~agree, "The builds agree"
    )
    return check.drop(columns="_merge").sort_values("item_code", ignore_index=True)


def _conversion(code: str, unit_printed: str) -> tuple[str, float | None, str]:
    unit = {"gm": "g", "litre": "litre", "no.": "no.", "": "kg"}[unit_printed]
    if code in NO_MASS_FACTOR:
        return unit, None, NO_MASS_FACTOR[code]
    if code in CONVERSIONS:
        factor, source = CONVERSIONS[code]
        return unit, factor, source
    if code == "269":
        return "g", 0.001, "FDQ section 6.7 subtotal of items recorded in (gm)"
    if unit in {"g", "kg"}:
        return unit, 0.001 if unit == "g" else 1.0, QUESTIONNAIRE
    raise ValueError(f"Item {code} requires a sourced {unit} conversion")


def build_items(questionnaire: Path, layout: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    sections = layout_sections(layout)
    primary = pd.DataFrame(_extract_primary(questionnaire, sections))
    second = pd.DataFrame(_extract_second(questionnaire, sections))
    if set(primary["section"]) != sections or set(second["section"]) != sections:
        raise ValueError("An item build is missing Level 05 questionnaire sections")
    comparison = _compare(primary, second)
    columns = ["unit", "kg_per_unit", "kg_per_unit_source"]
    for frame in (primary, second):
        frame[columns] = [
            _conversion(code, unit) for code, unit in zip(frame["item_code"], frame["unit_printed"], strict=True)
        ]
        # Explicit column types preserve floats and leading zeroes when rebuilding the CSVs.
        frame["kg_per_unit"] = frame["kg_per_unit"].astype(float)
    comparison = (
        comparison.merge(primary[["item_code", *columns]].rename(
            columns={column: f"{column}_build1" for column in columns}
        ), on="item_code", how="left")
        .merge(second[["item_code", *columns]].rename(
            columns={column: f"{column}_build2" for column in columns}
        ), on="item_code", how="left")
    )
    primary["unit_converted"] = primary["kg_per_unit"].notna() & primary["unit"].ne("kg")
    primary["questionnaire_source"] = QUESTIONNAIRE
    primary = primary[[*ITEM_COLUMNS, "unit_converted", "unit_printed",
                       "kg_per_unit_source", "questionnaire_page", "questionnaire_source"]]
    primary = primary.astype({"item_code": "string", "section": "string"})
    return primary.sort_values("item_code", ignore_index=True), comparison


def main() -> None:
    sources = ROOT / "data_raw" / "sources"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questionnaire", type=Path, default=sources / "hces_vol2.pdf")
    parser.add_argument("--layout", type=Path, default=sources / "hces_layout.xlsx")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data")
    options = parser.parse_args()
    items, comparison = build_items(options.questionnaire, options.layout)
    options.output_dir.mkdir(parents=True, exist_ok=True)
    items.to_csv(options.output_dir / "hces_items.csv", index=False, lineterminator="\n")
    comparison.to_csv(options.output_dir / "hces_items_build2.csv", index=False, lineterminator="\n")
    print(f"Compared two builds of {len(items)} HCES questionnaire items")


if __name__ == "__main__":
    main()
