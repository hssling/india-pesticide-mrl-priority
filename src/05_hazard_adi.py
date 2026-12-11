"""Build pesticide identities, source coverage, hazard tiers and ADIs."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
from mgp.jmpr import apply_jmpr_database  # noqa: E402
from mgp.hazard import hazard_tier, parse_adi_type, parse_adi_value, parse_codex_page, select_adi
from mgp.hazard_sources import (
    SourceRecord, echa_clp_records, echa_ed_records, epa_records, eu_records,
    exact_names, iarc_records, irac_records, match_source, who_records,
)
from mgp.sources import sha256

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STUDY24 = DATA / "study24"
PAGES = STUDY24 / "codex_pages"
INDEX = PAGES / "pesticide_index.html"
IDENTITY_COLUMNS = ["pesticide_key", "cas", "eu_name", "echa_name", "codex_name"]
ADI_COLUMNS = [
    "residue_def_key",
    "pesticide_keys",
    "adi_mg_kg_bw",
    "adi_type",
    "adi_source",
    "adi_year",
    "residue_definition_text",
]
HAZARD_COLUMNS = [
    "pesticide_key", "clp_carc", "clp_muta", "clp_repr", "clp_stot_re_ns", "iarc_group",
    "epa_descriptor", "who_class", "eu_ed", "ache_inhibitor", "eu_approved", "n_sources_assessed", "tier",
]
SOURCE_READERS = {
    "eu_active_substances": eu_records,
    "echa_annex_vi": echa_clp_records,
    "iarc_list": iarc_records,
    "who_hazard_2019": who_records,
    "echa_ed_list": echa_ed_records,
    "epa_carc": epa_records,
    "irac_moa": irac_records,
}
IDENTITY_SOURCES = ("eu_active_substances", "echa_annex_vi", "iarc_list", "who_hazard_2019")
# Organophosphates and carbamates outside the IRAC insecticide groups (iprobenfos is an OP fungicide, FRAC 6).
NON_IRAC_ACHE = {"iprobenfos": "organophosphate"}
# Dithiocarbamate limits (FSSAI, Codex, EU) are in mg CS2/kg; their ADIs are for the parent compound.
# Factor = molecular weight per unit / (CS2 units x 76.14). Mancozeb stands for the mancozeb group definition.
CS2_FACTORS = {"ziram": 305.8 / (2 * 76.14), "thiram": 240.4 / (2 * 76.14), "propineb": 289.8 / (2 * 76.14),
               "mancozeb": 541.0 / (4 * 76.14)}
COPPER_SALTS = ("copper hydroxide", "copper oxychloride", "copper sulfate", "copper sulfate tribasic")


def load_curated_matches(path: Path) -> dict[tuple[str, str], str]:
    """Source record names settled by two independent hand builds (data/hazard_name_matches*.csv)."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    return {(row.pesticide_key, row.source_id): row.source_name for row in table.itertuples(index=False)}


def load_corrections(path: Path) -> pd.DataFrame:
    """Corrections from the author's check: not_same_substance, note or cas, each with its reason."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _curated_row(key: str, source_id: str, rows: list[SourceRecord], name: str):
    found = [row for row in rows if row.name == name]
    if not found:
        raise ValueError(f"Curated match not in {source_id}: {key!r} -> {name!r}")
    # The most informative record when a name repeats: an ADI, then the most CLP categories.
    best = max(found, key=lambda row: (bool(row.values.get("tox_value_adi")), len(row.values.get("categories", ""))))
    if source_id == "eu_active_substances":
        links = sorted({row.values.get("pesticide_residue_linked", "") for row in found} - {""})
        best = SourceRecord(best.name, best.cas, best.locator,
                            {**best.values, "pesticide_residue_linked": " | ".join(links)})
    return "curated", found, best


def apply_copper_group(eu: pd.DataFrame, eu_rows: list[SourceRecord]) -> pd.DataFrame:
    """The EU sets one ADI for copper compounds; the member salts carry none of their own."""
    group = next(row for row in eu_rows
                 if row.name == "Copper compounds" and parse_adi_value(row.values["tox_value_adi"]) is not None)
    year = re.search(r"\b20\d{2}\b", group.values["tox_source_adi"])
    rows = [{"residue_def_key": "copper compounds", "pesticide_keys": key,
             "adi_mg_kg_bw": parse_adi_value(group.values["tox_value_adi"]), "adi_type": "group",
             "adi_source": "eu", "adi_year": int(year[0]) if year else None,
             "residue_definition_text": "Copper compounds"} for key in COPPER_SALTS]
    kept = eu[~eu["pesticide_keys"].isin(COPPER_SALTS)]
    return pd.concat([kept, pd.DataFrame(rows, columns=ADI_COLUMNS)], ignore_index=True)


class _CodexIndexParser:
    """Small HTML anchor reader for the already cached official Codex index."""

    def __init__(self, html_text: str) -> None:
        from html.parser import HTMLParser

        class Parser(HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=True)
                self.entries: dict[str, str] = {}
                self.current_id: str | None = None
                self.current_text: list[str] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if tag.casefold() == "a":
                    href = dict(attrs).get("href") or ""
                    match = re.search(r"[?&]pestId=([^&]+)", href, re.I)
                    if match:
                        self.current_id = match.group(1)
                        self.current_text = []

            def handle_data(self, data: str) -> None:
                if self.current_id:
                    self.current_text.append(data)

            def handle_endtag(self, tag: str) -> None:
                if tag.casefold() == "a" and self.current_id:
                    name = " ".join("".join(self.current_text).split())
                    if name:
                        self.entries[name] = self.current_id
                    self.current_id = None
                    self.current_text = []

        parser = Parser()
        parser.feed(html_text)
        self.entries = parser.entries


def _pinned_keys() -> pd.DataFrame:
    pinned = pd.read_csv(DATA / "study24" / "data" / "codex_pesticides.csv", dtype=str, keep_default_na=False)
    second = pd.read_csv(DATA / "pesticide_ids_build2.csv", dtype=str, keep_default_na=False)
    if pinned["pesticide_key"].duplicated().any() or second["pesticide_key"].duplicated().any():
        raise ValueError("pesticide identifier builds contain duplicate keys")
    if set(pinned["pesticide_key"]) != set(second["pesticide_key"]):
        raise ValueError("pesticide identifier builds cover different pesticide keys")
    merged = pinned[["pesticide_key", "codex_name"]].merge(
        second[["pesticide_key", "codex_name"]],
        on="pesticide_key",
        how="outer",
        suffixes=("_a", "_b"),
        validate="one_to_one",
    )
    disagreement = merged[merged.codex_name_a != merged.codex_name_b]
    if not disagreement.empty:
        raise ValueError(f"independent Codex-name builds disagree for {len(disagreement)} keys")
    return pinned


def _read_official_sources() -> dict[str, list[SourceRecord] | None]:
    register = pd.read_csv(DATA / "source_register.csv", dtype=str, keep_default_na=False).set_index("source_id")
    result = {}
    for source_id, reader in SOURCE_READERS.items():
        if source_id not in register.index or register.loc[source_id, "status"] != "archived":
            result[source_id] = None
            continue
        record = register.loc[source_id]
        path = ROOT / record["file"]
        if not path.is_file():
            result[source_id] = None
            continue
        if sha256(path) != record["sha256"]:
            raise ValueError(f"{source_id} archive differs from the registered SHA-256")
        result[source_id] = reader(path)
    return result


def _eu_active_matches(
    target_keys: set[str], source_path: Path | None = None
) -> dict[str, dict[str, object]]:
    """Return unambiguous exact-name matches when only an EU extract is supplied."""
    source = source_path or (ROOT / "data_raw" / "sources" / "eu_active_substances.jsonl")
    records = eu_records(source) if source.is_file() else []
    result = {}
    for key in sorted(target_keys):
        status, matches = match_source(key, "", records)
        if status == "exact_name":
            result[key] = {"substance_name": matches[0].name, **matches[0].values}
    return result


def _epa_has_assessment(record: SourceRecord) -> bool:
    value = record.values["epa_descriptor"].casefold()
    return bool(value) and not value.startswith((
        "see:", "classification not available", "not required", "data are inadequate", "not evaluated",
    ))


def _match_rows(key: str, cas: str, source_id: str, rows: list[SourceRecord] | None):
    if rows is None:
        return "source_unavailable", [], None
    status, candidates = match_source(key, cas, rows, cas_only=source_id == "epa_carc")
    if source_id == "epa_carc" and status == "ambiguous" and cas and all(cas in row.cas for row in candidates):
        assessments = [row for row in candidates if _epa_has_assessment(row)]
        if len(assessments) == 1:
            return "exact_cas", candidates, assessments[0]
    if source_id == "eu_active_substances" and status == "ambiguous":
        exact = exact_names(key, candidates)
        shortlisted = exact or candidates
        substance_records = {
            (row.name, row.cas, row.locator, tuple((k, v) for k, v in row.values.items() if k != "pesticide_residue_linked"))
            for row in shortlisted
        }
        if len(substance_records) == 1:
            row = shortlisted[0]
            links = sorted({item.values["pesticide_residue_linked"] for item in shortlisted if item.values.get("pesticide_residue_linked")})
            merged = SourceRecord(row.name, row.cas, row.locator, {
                **row.values, "pesticide_residue_linked": " | ".join(links),
            })
            method = "exact_cas_name" if cas and exact else "exact_cas" if cas else "exact_name"
            return method, candidates, merged
    selected = candidates[0] if status in {"exact_cas", "exact_name"} else None
    return status, candidates, selected


def build_assessments(pinned: pd.DataFrame, sources: dict[str, list[SourceRecord] | None], curated=None,
                      corrections: pd.DataFrame | None = None):
    curated = curated or {}
    fixes = {} if corrections is None else {
        (row.pesticide_key, row.source_id): row for row in corrections.itertuples(index=False)}
    applied = set()
    identities = []
    hazards = []
    audit = []
    eu_matches = {}
    chemical_classes = {}
    for row in pinned.itertuples(index=False):
        key = row.pesticide_key
        cas_evidence = {
            source_id: {cas for record in exact_names(key, sources[source_id] or []) for cas in record.cas}
            for source_id in IDENTITY_SOURCES
        }
        evidence = [values for values in cas_evidence.values() if values]
        cas_candidates = set.intersection(*evidence) if evidence else set()
        cas = next(iter(cas_candidates)) if len(cas_candidates) == 1 else ""
        cas_status = "resolved" if cas else "ambiguous" if evidence else "unmatched"
        identity_fix = fixes.get((key, "identity_cas"))
        if identity_fix is not None:
            cas, cas_status = identity_fix.value, "author_resolved"
            applied.add((key, "identity_cas"))
        audit.append({
            "pesticide_key": key, "source_id": "identity_cas",
            "match_status": cas_status,
            "match_note": identity_fix.reason if identity_fix is not None else "",
            "source_assessed": "", "selected_locator": "",
            "evidence": json.dumps({name: sorted(values) for name, values in cas_evidence.items()}),
        })
        ids = {"pesticide_key": key, "cas": cas, "codex_name": row.codex_name}
        flags = {"pesticide_key": key}
        assessed_sources = 0
        for source_id, source_rows in sources.items():
            status, candidates, chosen = _match_rows(key, cas, source_id, source_rows)
            if source_rows and (key, source_id) in curated:
                status, candidates, chosen = _curated_row(key, source_id, source_rows, curated[key, source_id])
            elif chosen and not cas and evidence and chosen.cas:
                status, chosen = "ambiguous_identity", None
            note = ""
            fix = fixes.get((key, source_id))
            if fix is not None:
                applied.add((key, source_id))
                if fix.action == "not_same_substance":
                    status, chosen, note = "not_same_substance", None, fix.reason
                elif fix.action == "note" and chosen:
                    note = fix.value
                else:
                    raise ValueError(f"Correction cannot be applied: {key!r} {source_id} {fix.action}")
            assessed = False
            if chosen:
                fields = chosen.values
                if source_id == "eu_active_substances":
                    ids["eu_name"] = chosen.name
                    flags["eu_approved"] = fields["substance_status"]
                    eu_matches[key] = {"substance_name": chosen.name, **fields}
                elif source_id == "echa_annex_vi":
                    ids["echa_name"] = chosen.name
                    flags.update({field: value for field, value in fields.items() if field.startswith("clp_")})
                    assessed = bool(fields["categories"])
                elif source_id == "iarc_list":
                    flags["iarc_group"] = fields["iarc_group"]
                    assessed = bool(fields["iarc_group"])
                elif source_id == "who_hazard_2019" and fields["who_class"] not in {"O", "FM"}:
                    flags["who_class"] = fields["who_class"]
                    assessed = True
                elif source_id == "echa_ed_list" and fields["eu_ed"]:
                    flags["eu_ed"] = fields["eu_ed"]
                    assessed = True
                elif source_id == "epa_carc" and _epa_has_assessment(chosen):
                    flags["epa_descriptor"] = fields["epa_descriptor"]
                    assessed = True
                elif source_id == "irac_moa":
                    flags["ache_inhibitor"] = "yes"
                    chemical_classes[key] = {"1A": "carbamate", "1B": "organophosphate"}[fields["irac_group"]]
                    assessed = True
            assessed_sources += assessed
            audit.append({
                "pesticide_key": key, "source_id": source_id, "match_status": status,
                "source_assessed": "yes" if assessed else "",
                "match_note": note,
                "selected_locator": chosen.locator if chosen else "",
                "evidence": json.dumps([
                    {"name": candidate.name, "cas": candidate.cas, "locator": candidate.locator, **candidate.values}
                    for candidate in candidates
                ], ensure_ascii=False),
            })
        if key in NON_IRAC_ACHE:
            flags["ache_inhibitor"] = "yes"
            chemical_classes[key] = NON_IRAC_ACHE[key]
        flags["n_sources_assessed"] = assessed_sources
        flags["tier"] = hazard_tier(flags)
        identities.append(ids)
        hazards.append(flags)
    unused = sorted(set(fixes) - applied)
    if unused:
        raise ValueError(f"Corrections that match no pesticide and source: {unused}")
    return (
        pd.DataFrame(identities, columns=IDENTITY_COLUMNS).fillna(""),
        pd.DataFrame(hazards, columns=HAZARD_COLUMNS).fillna(""),
        pd.DataFrame(audit), eu_matches, chemical_classes,
    )


def build_jmpr_partial(ids: pd.DataFrame, index_html: str, page_dir: Path) -> pd.DataFrame:
    """Extract Codex/JMPR ADI rows for named pesticides with cached detail pages."""
    index = _CodexIndexParser(index_html).entries
    rows: list[dict[str, object]] = []
    for record in ids.to_dict("records"):
        codex_name = record["codex_name"].strip()
        page_id = index.get(codex_name)
        if not codex_name or not page_id:
            continue
        page_path = page_dir / f"pest_{page_id}.html"
        if not page_path.exists():
            continue
        parsed = parse_codex_page(page_path.read_text(encoding="utf-8", errors="replace"))
        # The Codex group MRL is wider than the ADI's explicit EBDC scope.
        ebdcs = re.search(r"\bEBDCs:\s*([^)]+)", str(parsed["adi_note"]))
        if ebdcs:
            members = {item.strip() for item in re.split(r",|\band\b", ebdcs[1].casefold())}
            if record["pesticide_key"] not in members:
                continue
        definition = str(parsed["residue_def_intake"] or parsed["residue_def_compliance"])
        key_source = re.sub(r"[^a-z0-9]+", " ", definition.casefold()).strip()
        rows.append(
            {
                "residue_def_key": key_source or record["pesticide_key"],
                "pesticide_keys": record["pesticide_key"],
                "adi_mg_kg_bw": parsed["adi_high"],
                "adi_type": parsed["adi_type"],
                "adi_source": "jmpr",
                "adi_year": parsed["adi_year"],
                "residue_definition_text": definition,
            }
        )
    return pd.DataFrame(rows, columns=ADI_COLUMNS)


def build_eu_adi_partial(matches: dict[str, dict[str, str]]) -> pd.DataFrame:
    """Extract EU ADI candidates from the resolved EU active-substance records."""
    rows = []
    for key, record in matches.items():
        raw = record["tox_value_adi"]
        year = re.search(r"\b(?:19|20)\d{2}\b", record["tox_source_adi"])
        adi_type = parse_adi_type(raw)
        if raw.strip().casefold().startswith("not appl") and record.get("substance_status") == "Approved":
            adi_type = "not_specified"  # approved with no ADI considered necessary (e.g. sulfur)
        rows.append({
            "residue_def_key": key,
            "pesticide_keys": key,
            "adi_mg_kg_bw": parse_adi_value(raw),
            "adi_type": adi_type,
            "adi_source": "eu",
            "adi_year": int(year[0]) if year else None,
            # MRL definitions linked to the active-substance record have a different scope.
            "residue_definition_text": record["substance_name"],
        })
    return pd.DataFrame(rows, columns=ADI_COLUMNS)


def build_adi(ids: pd.DataFrame, jmpr: pd.DataFrame, eu: pd.DataFrame, classes: dict[str, str]) -> pd.DataFrame:
    """Resolve the hierarchy and collapse explicitly shared JMPR ADIs."""
    primary = {row["pesticide_keys"]: row for row in jmpr.to_dict("records") if row["adi_type"] != "none"}
    secondary = {row["pesticide_keys"]: row for row in eu.to_dict("records") if row["adi_type"] != "none"}
    groups = {}
    for key in ids["pesticide_key"]:
        selected = primary.get(key) or secondary.get(key)
        if not selected:
            amount, adi_type, source = select_adi(None, None, classes.get(key, ""))
            selected = dict(zip(ADI_COLUMNS, (key, key, amount, adi_type, source, None, ""), strict=True))
        group = selected["residue_def_key"] if selected["adi_type"] == "group" else key
        if group in groups:
            existing = groups[group]
            for field in ("adi_source", "adi_type", "adi_mg_kg_bw", "residue_definition_text"):
                if existing[field] != selected[field]:
                    raise ValueError(f"Conflicting ADI values for residue definition {group!r}")
            existing["pesticide_keys"] += f";{key}"
        else:
            groups[group] = {**selected, "residue_def_key": group}
    result = pd.DataFrame(groups.values(), columns=ADI_COLUMNS)
    result["adi_year"] = result["adi_year"].astype("Int64")
    result["cs2_factor"] = [
        round(next((CS2_FACTORS[key] for key in str(row).split(";") if key in CS2_FACTORS), 1.0), 3)
        for row in result["pesticide_keys"]
    ]
    return result


def main() -> int:
    sources = _read_official_sources()
    curated = load_curated_matches(DATA / "hazard_name_matches.csv")
    corrections = load_corrections(DATA / "author_corrections.csv")
    ids, hazards, audit, eu_matches, classes = build_assessments(_pinned_keys(), sources, curated, corrections)
    ids.to_csv(DATA / "pesticide_ids.csv", index=False)
    audit.to_csv(DATA / "pesticide_source_matches.csv", index=False)
    matched_columns = [
        "pesticide_key", "substance_name", "as_cas_number", "substance_status",
        "tox_value_adi", "classification_reg_1272", "pesticide_residue_linked",
    ]
    eu_match_rows = [
        {"pesticide_key": key, **{col: record.get(col, "") or "" for col in matched_columns[1:]}}
        for key, record in eu_matches.items()
    ]
    pd.DataFrame(eu_match_rows, columns=matched_columns).to_csv(DATA / "eu_active_substances_matched.csv", index=False)
    partial = build_jmpr_partial(ids, INDEX.read_text(encoding="utf-8", errors="replace"), PAGES)
    database = pd.read_csv(DATA / "jmpr_database.csv", dtype=str).fillna("").to_dict("records")
    partial = apply_jmpr_database(partial, database)
    partial.to_csv(DATA / "pesticide_adi_jmpr_partial.csv", index=False)
    eu_partial = apply_copper_group(build_eu_adi_partial(eu_matches), sources["eu_active_substances"])
    eu_partial.to_csv(DATA / "pesticide_adi_eu_partial.csv", index=False)

    missing = [source for source, rows in sources.items() if rows is None]
    if missing:
        print(f"Unarchived sources: {', '.join(missing)}. See pesticide_source_matches.csv for source coverage.")
    if sources["irac_moa"] is None:
        return 2  # The TTC selection needs the archived IRAC group 1A/1B list.
    adi = build_adi(ids, partial, eu_partial, classes)
    hazards.to_csv(DATA / "pesticide_hazard.csv", index=False)
    adi.to_csv(DATA / "pesticide_adi.csv", index=False)
    print(f"Wrote {len(ids)} pesticide identities, {len(hazards)} hazard rows and {len(adi)} ADI rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
