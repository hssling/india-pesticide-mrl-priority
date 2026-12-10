"""Build the 915-pair S1 benchmark table from pinned Codex and EU sources."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mgp.benchmarks import (  # noqa: E402
    definition_differs,
    eu_definition_differs,
    fresh_basis_row,
    parse_eu_mrl,
    pick_s1,
    rice_basis_row,
)
from mgp.hazard import parse_codex_page

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STUDY24 = DATA / "study24"
EU_URL = (
    "https://api.datalake.sante.service.ec.europa.eu/sante/pesticides/"
    "pesticide-residues-mrls-download?language_code=EN&format=json&api-version=v3.0"
)
EUR_LEX = "https://eur-lex.europa.eu/eli/reg/2018/62/oj/eng"

# Product codes are transcribed from the Commission's English MRL export,
# itself based on Annex I to Regulation (EC) No 396/2005. Broad categories
# remain explicitly marked as grouped mappings.
PRODUCT_CODES = {
    "apple": ("0130010", "commodity"), "banana": ("0163020", "commodity"),
    "barley": ("0500010", "commodity"), "bean": ("0300010", "grouped"),
    "betel leaf": ("0256990", "grouped"), "bitter gourd": ("0239000", "grouped"),
    "black gram": ("0300990", "grouped"), "black pepper": ("0820060", "commodity"),
    "brinjal": ("0231030", "commodity"), "cabbage": ("0242020", "commodity"),
    "capsicum": ("0231020", "commodity"), "cardamom": ("0820040", "commodity"),
    "cashew": ("0120030", "commodity"), "cauliflower": ("0241020", "commodity"),
    "cherry": ("0140020", "commodity"), "chickpea": ("0300010", "grouped"),
    "chilli": ("0820990", "grouped"), "cluster bean": ("0260990", "grouped"),
    "coconut": ("0120050", "commodity"), "coffee": ("0620000", "commodity"),
    "coriander": ("0810040", "commodity"), "cottonseed": ("0401090", "commodity"),
    "cowpea": ("0300990", "grouped"), "cucumber": ("0232010", "commodity"),
    "cucurbits": ("0230000", "grouped"), "cumin": ("0810050", "commodity"),
    "french bean": ("0260010", "commodity"), "garlic": ("0220010", "commodity"),
    "gherkin": ("0232020", "commodity"), "ginger": ("0840020", "commodity"),
    "grape": ("0151000", "grouped"), "grapefruit": ("0110010", "commodity"),
    "green gram": ("0300990", "grouped"), "groundnut": ("0401020", "commodity"),
    "group:citrus": ("0110000", "grouped"), "group:dry fruits": ("0120000", "grouped"),
    "group:food grains": ("0500000", "grouped"), "group:nuts": ("0120000", "grouped"),
    "group:oil seeds": ("0400000", "grouped"), "group:processed food": ("1300000", "grouped"),
    "group:spices": ("0800000", "grouped"), "group:vegetables": ("0200000", "grouped"),
    "kidney bean": ("0300010", "commodity"), "maize": ("0500030", "commodity"),
    "mango": ("0163030", "commodity"), "mint": ("0256990", "grouped"),
    "mustard": ("0401080", "commodity"), "okra": ("0231040", "commodity"),
    "onion": ("0220020", "commodity"), "pea": ("0300030", "commodity"),
    "peach": ("0140030", "commodity"), "pear": ("0130020", "commodity"),
    "pearl millet": ("0500990", "grouped"), "pigeon pea": ("0300990", "grouped"),
    "plum": ("0140040", "commodity"), "pomegranate": ("0163050", "commodity"),
    "poppy": ("0401030", "commodity"), "potato": ("0211000", "commodity"),
    "rice": ("0500060", "commodity"), "ridge gourd": ("0232990", "grouped"),
    "safflower": ("0401110", "commodity"), "sesame": ("0401040", "commodity"),
    "sorghum": ("0500080", "commodity"), "soybean": ("0401070", "commodity"),
    "sugar beet": ("0900010", "commodity"), "sugarcane": ("0900020", "commodity"),
    "sunflower": ("0401050", "commodity"), "tea": ("0610000", "commodity"),
    "tomato": ("0231010", "commodity"), "turmeric": ("0840030", "commodity"),
    "watermelon": ("0233030", "commodity"), "wheat": ("0500090", "commodity"),
}


def _norm(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def build_product_map(crops: list[str]) -> pd.DataFrame:
    rows = []
    for crop in crops:
        code, mapping = PRODUCT_CODES.get(crop, ("", "unmapped"))
        note = "Exact product or commodity-group match in the Commission MRL export."
        if mapping == "grouped":
            note = "Nearest Annex I group; broader than the Study 24 crop key."
        if crop in {"betel leaf", "mint"}:
            note = "Mapped to Annex I other herbs; crop-specific identity is not listed."
        if crop == "pearl millet":
            note = "Mapped to Annex I other cereals; pearl millet has no individual product code."
        rows.append({"crop_key": crop, "eu_product_code": code, "mapping_type": mapping,
                     "mapping_note": note, "source_url": EUR_LEX})
    return pd.DataFrame(rows)


def _codex_definitions() -> dict[str, str]:
    index_path = STUDY24 / "codex_pages" / "pesticide_index.html"
    if not index_path.exists():
        return {}
    from html.parser import HTMLParser

    class Parser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.current = None
            self.name_parts: list[str] = []
            self.entries: dict[str, str] = {}

        def handle_starttag(self, tag, attrs):
            if tag.casefold() == "a":
                href = dict(attrs).get("href") or ""
                match = re.search(r"[?&]pestId=([^&]+)", href, re.I)
                if match:
                    self.current = match.group(1)
                    self.name_parts = []

        def handle_data(self, data):
            if self.current:
                self.name_parts.append(data)

        def handle_endtag(self, tag):
            if tag.casefold() == "a" and self.current:
                name = " ".join("".join(self.name_parts).split())
                self.entries[name] = self.current
                self.current = None

    parser = Parser()
    parser.feed(index_path.read_text(encoding="utf-8", errors="replace"))
    result = {}
    for row in pd.read_csv(STUDY24 / "data" / "codex_pesticides.csv", dtype=str).fillna("").to_dict("records"):
        page_id = parser.entries.get(row["codex_name"], "")
        page = STUDY24 / "codex_pages" / f"pest_{page_id}.html"
        if page_id and page.exists():
            result[row["pesticide_key"]] = str(parse_codex_page(page.read_text(encoding="utf-8", errors="replace"))["residue_def_compliance"] or "")
    return result


def _fssai_definitions() -> dict[str, str]:
    synonyms = pd.read_csv(STUDY24 / "data" / "pesticide_synonyms.csv", dtype=str).fillna("")
    result: dict[str, str] = {}
    for row in synonyms.to_dict("records"):
        note = row.get("source", "")
        if note.casefold().startswith("fssai residue definition"):
            result.setdefault(row.get("parent_for_mrl", ""), note.removeprefix("FSSAI residue definition "))
    return result


def _load_eu_export(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["pesticide_key", "eu_product_code", "mrl", "eu_residue_def"])
    synonyms = pd.read_csv(STUDY24 / "data" / "pesticide_synonyms.csv", dtype=str).fillna("")
    uncovered = pd.read_csv(STUDY24 / "outputs" / "census_pairs.csv", dtype=str)
    target_keys = set(uncovered.loc[uncovered.category.eq("registered_no_mrl"), "pesticide_key"])
    aliases: dict[str, set[str]] = {}
    for row in synonyms.to_dict("records"):
        key = row.get("parent_for_mrl", "").strip()
        alias = _norm(row.get("iso_name") or row.get("name_raw"))
        if key in target_keys and alias:
            aliases.setdefault(alias, set()).add(key)
    # Longer aliases win. Tied aliases retain all parent keys, which is needed
    # for Study 24's explicitly shared residue definitions.
    aliases_by_length = sorted(aliases.items(), key=lambda item: len(item[0]), reverse=True)
    selected_codes = set(build_product_map(uncovered["crop_key"].unique()).eu_product_code) - {""}
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            item = json.loads(line)
            code = str(item.get("product_code", "")).strip()
            if code not in selected_codes or item.get("applicability_text", "").casefold() != "applicable":
                continue
            residue = _norm(item.get("pesticide_residue_name", ""))
            matches: set[str] = set()
            best = 0
            for alias, keys in aliases_by_length:
                if len(alias) < best:
                    break
                if alias and (residue == alias or f" {alias} " in f" {residue} "):
                    if len(alias) > best:
                        matches.clear()
                        best = len(alias)
                    matches.update(keys)
            for key in matches:
                value = str(item.get("mrl_value", ""))
                rows.append({"pesticide_key": key, "eu_product_code": code, "mrl": value,
                             "eu_residue_def": str(item.get("pesticide_residue_name", "")).strip(),
                             "application_date": str(item.get("application_date", ""))})
    return pd.DataFrame(rows)


def main() -> None:
    census = pd.read_csv(STUDY24 / "outputs" / "census_pairs.csv", dtype={"pesticide_key": str, "crop_key": str})
    pairs = census.loc[census.category.eq("registered_no_mrl"), ["pesticide_key", "crop_key"]].copy()
    if pairs.duplicated().any() or len(pairs) != 915:
        raise ValueError("pinned Study 24 uncovered set must contain exactly 915 unique pairs")
    product_map = build_product_map(sorted(pairs.crop_key.unique()))
    product_map.to_csv(DATA / "eu_product_map.csv", index=False)

    codex = pd.read_csv(STUDY24 / "outputs" / "q4_codex.csv", dtype=str).fillna("")
    definitions = _codex_definitions()
    fssai_defs = _fssai_definitions()
    eu_path = ROOT / "data_raw" / "sources" / "eu_mrls.jsonl"
    relevant_path = DATA / "eu_mrls_relevant.csv"
    if eu_path.exists():
        eu = _load_eu_export(eu_path)
    elif relevant_path.exists():
        eu = pd.read_csv(relevant_path, dtype=str).fillna("")
    else:
        eu = pd.DataFrame(columns=["pesticide_key", "eu_product_code", "mrl", "eu_residue_def"])
    if not eu.empty:
        eu["eu_product_code"] = eu["eu_product_code"].astype(str)
        eu = eu.sort_values("application_date").drop_duplicates(["pesticide_key", "eu_product_code"], keep="last")
    eu_lookup = {(str(r.pesticide_key), str(r.eu_product_code)): r._asdict() for r in eu.itertuples(index=False)}
    cxl = pd.read_csv(STUDY24 / "data" / "codex_cxl.csv", dtype=str).fillna("").to_dict("records")
    codex_lookup = {
        (r.pesticide_key, r.crop_key): (
            fresh_basis_row(r._asdict(), cxl) if r.crop_key == "chilli" else r._asdict()
        )
        for r in codex.itertuples(index=False)
    }
    code_lookup = product_map.set_index("crop_key").eu_product_code.to_dict()

    rows = []
    for row in pairs.itertuples(index=False):
        c = codex_lookup.get((row.pesticide_key, row.crop_key)) or {}
        eu_row = eu_lookup.get((row.pesticide_key, code_lookup.get(row.crop_key, "")), {})
        eu_limit, loq = parse_eu_mrl(eu_row.get("mrl", ""))
        paddy_limit, _ = pick_s1(c, eu_row)
        if row.crop_key == "rice" and c:
            c = rice_basis_row(c, cxl)
        limit, source = pick_s1(c, eu_row)
        from_codex = source.startswith("codex")
        cdef = definitions.get(row.pesticide_key, "")
        fdef = fssai_defs.get(row.pesticide_key, "parent")
        eu_def = str(eu_row.get("eu_residue_def", "")) if source == "eu" else ""
        if source == "eu":
            differs = eu_definition_differs(eu_def, row.pesticide_key, fdef)
        else:
            differs = definition_differs(cdef, fdef) if cdef else False
        rows.append({"pesticide_key": row.pesticide_key, "crop_key": row.crop_key,
                     "s1_limit": limit, "s1_source": source, "eu_loq_flag": bool(loq),
                     "codex_def": cdef, "eu_def": eu_def, "fssai_def": fdef,
                     "definition_differs": differs,
                     "basis_factor": c.get("basis_factor", 1.0) if from_codex else 1.0,
                     "s1_commodity": c.get("cxl_commodity", "") if from_codex else "",
                     "paddy_limit": paddy_limit if row.crop_key == "rice" else limit})
    result = pd.DataFrame(rows)
    result.to_csv(DATA / "benchmarks.csv", index=False)
    if not eu.empty:
        eu.to_csv(DATA / "eu_mrls_relevant.csv", index=False)
    print(f"Wrote {len(result)} S1 benchmark rows ({result.s1_source.value_counts().to_dict()}); ")
    print(f"EU export present: {eu_path.exists()}; relevant EU matches: {len(eu)}; LOQ rows: {int(result.eu_loq_flag.sum())}")


if __name__ == "__main__":
    main()
