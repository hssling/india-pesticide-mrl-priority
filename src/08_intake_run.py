"""P1-P3: hazard profile, dietary reach and theoretical maximum (screening) intake."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp import runs  # noqa: E402
from mgp.consumption import allocate_coarse_grains, build_crop_consumption  # noqa: E402

BW_KG = 60.0
INPUTS = [
    "data/study24/outputs/census_pairs.csv",
    "data/study24/outputs/census_S1_crop_specific.csv",
    "data/study24/outputs/q7_defaults.csv",
    "data/codex_crop_groups.csv",
    "data/benchmarks.csv",
    "data/crop_diet_map.csv",
    "data/pesticide_hazard.csv",
    "data/pesticide_adi.csv",
    "data/pesticide_adi_eu_partial.csv",
    "outputs/hces_state_item.csv",
]


def _read(root: Path, name: str, **options) -> pd.DataFrame:
    return pd.read_csv(root / name, **options)


def _food_pairs(census: pd.DataFrame, categories: tuple[str, ...]) -> pd.DataFrame:
    keep = census["category"].isin(categories) & census["stratum"].isin(runs.FOOD_STRATA)
    pairs = census.loc[keep, ["pesticide_key", "crop_key", "category", "mrl_mg_kg"]].copy()
    pairs["mrl_mg_kg"] = pd.to_numeric(pairs["mrl_mg_kg"], errors="coerce")
    return pairs


def build(root: Path = ROOT) -> dict[str, pd.DataFrame]:
    text = {"dtype": str, "keep_default_na": False}
    census = _read(root, INPUTS[0], **text)
    variant = _read(root, INPUTS[1], **text)
    defaults = _read(root, INPUTS[2])
    codex_groups = _read(root, INPUTS[3], **text)
    benchmarks = _read(root, INPUTS[4])
    crop_map = _read(root, INPUTS[5], **text)
    hazard = _read(root, INPUTS[6], **text)
    adi = _read(root, INPUTS[7])
    eu_adi = _read(root, INPUTS[8])
    hces = allocate_coarse_grains(_read(root, INPUTS[9], **text))

    registered = ("registered_with_mrl", "registered_no_mrl")
    pairs = _food_pairs(census, registered)
    uncovered = pairs[pairs["category"].eq("registered_no_mrl")]
    if len(uncovered) != 915 or uncovered["pesticide_key"].nunique() != 226:
        raise ValueError("The uncovered set must be 915 pairs and 226 pesticides")
    keys = set(uncovered["pesticide_key"])

    members = adi["pesticide_keys"].str.split(";")
    in_scope = adi[members.map(lambda value: bool(keys & set(value)))]
    definitions = set(in_scope["residue_def_key"])
    def_of = {key: row.residue_def_key for row in adi.itertuples(index=False)
              for key in row.pesticide_keys.split(";")}

    cons = build_crop_consumption(hces, crop_map)

    def summary(run_pairs=pairs, run_cons=cons, run_adi=adi, run_defaults=defaults, run_bench=benchmarks, **options):
        intake = runs.run_scenarios(run_pairs, run_bench, run_defaults, run_cons, run_adi, **options)
        intake = intake[intake["residue_def_key"].isin(definitions)]
        return intake, runs.definition_summary(intake, run_adi)

    intake, primary = summary(bw=BW_KG)

    # --- sensitivities
    flagged = benchmarks.loc[benchmarks["definition_differs"].astype(bool), ["pesticide_key", "crop_key"]]
    same_def = pairs.merge(flagged, how="left", indicator=True).query("_merge == 'left_only'").drop(columns="_merge")

    extra = _food_pairs(census, ("mrl_not_registered",)).dropna(subset=["mrl_mg_kg"])
    widened = adi.copy()
    for name, host in runs.SHARED_MEMBERS.items():
        row = widened["pesticide_keys"].str.split(";").map(lambda value: host in value)
        widened.loc[row, "pesticide_keys"] += f";{name}"

    specific = _food_pairs(variant, registered)
    spice_limit = defaults[defaults["spice"].astype(bool)].drop_duplicates("crop_key").set_index("crop_key")["applicable_limit"]
    new = specific[specific["category"].eq("registered_no_mrl")].merge(
        defaults[["pesticide_key", "crop_key"]], how="left", indicator=True).query("_merge == 'left_only'")
    specific_defaults = pd.concat([defaults, new[["pesticide_key", "crop_key"]].assign(
        applicable_limit=new["crop_key"].map(spice_limit).fillna(0.01))], ignore_index=True)

    groups = dict(zip(codex_groups["crop_key"], codex_groups["codex_group"]))
    groups = {crop: group for crop, group in groups.items() if group}

    variants = {
        "X_bw55": {"bw": 55.0},
        "X_bw50": {"bw": 50.0},
        "X_chilli7": {"run_cons": build_crop_consumption(hces, runs.chilli_factor_map(crop_map, 7))},
        "X_adi_eu_first": {"run_adi": runs.eu_first_adi(adi, eu_adi)},
        "X_fill_maxfssai": {"adjust": lambda limits: runs.fill_max_fssai(limits, census)},
        "X_crop_specific": {"run_pairs": specific, "run_defaults": specific_defaults},
        "X_unregistered": {"run_pairs": pd.concat([pairs, extra], ignore_index=True), "run_adi": widened},
        "X_def_differs_drop": {"run_pairs": same_def},
        "X_nodiet_impute": {"run_cons": runs.impute_no_diet(cons, crop_map, groups)},
        "X_grouped_upper": {"run_cons": build_crop_consumption(hces, crop_map, grouped="upper")},
        "X_grouped_zero": {"run_cons": build_crop_consumption(hces, crop_map, grouped="zero")},
        "X_rice_milled": {"run_cons": build_crop_consumption(hces, runs.milled_rice_map(crop_map)),
                          "run_bench": runs.unadjusted_benchmarks(benchmarks)},
        "X_rice_paddy": {"run_bench": runs.paddy_limit_benchmarks(benchmarks)},
        "X_p90": {"run_cons": build_crop_consumption(runs.p90_means(hces), crop_map)},
    }
    sensitivity = [primary.assign(sensitivity="primary")]
    for name, options in variants.items():
        sensitivity.append(summary(**{"bw": BW_KG, **options})[1].assign(sensitivity=name))
    sensitivity = pd.concat(sensitivity, ignore_index=True)
    sensitivity = sensitivity[["sensitivity", *primary.columns]]

    # --- P1 hazard profile
    per_pesticide = uncovered.groupby("pesticide_key").size().rename("n_uncovered_pairs")
    registered_count = pairs.groupby("pesticide_key").size().rename("n_registered_food_pairs")
    no_diet = set(crop_map.loc[crop_map["status"].eq("no_diet_data"), "crop_key"])
    no_diet_count = uncovered["crop_key"].isin(no_diet).groupby(uncovered["pesticide_key"]).sum()
    profile = hazard[hazard["pesticide_key"].isin(keys)].copy()
    profile["residue_def_key"] = profile["pesticide_key"].map(def_of)
    info = adi.set_index("residue_def_key")
    for column in ("adi_mg_kg_bw", "adi_type", "adi_source"):
        profile[column] = profile["residue_def_key"].map(info[column])
    profile["n_uncovered_pairs"] = profile["pesticide_key"].map(per_pesticide)
    profile["n_registered_food_pairs"] = profile["pesticide_key"].map(registered_count)
    profile["n_uncovered_pairs_no_diet"] = profile["pesticide_key"].map(no_diet_count).astype(int)
    profile = profile.sort_values("pesticide_key", ignore_index=True)

    # --- P2 reach
    totals = runs.crop_totals(cons)
    individual = [row.crop_key for row in crop_map.itertuples(index=False)
                  if row.status != "no_diet_data" and not runs.is_family(row.crop_key)]
    reach = runs.state_reach(totals, individual)
    national = totals[totals["domain"].eq("national")].set_index("crop_key")["g_day"]
    split = set(cons.loc[cons["share"].lt(1), "crop_key"])
    p2 = uncovered[["pesticide_key", "crop_key"]].merge(
        benchmarks[["pesticide_key", "crop_key", "s1_source", "s1_limit", "definition_differs"]],
        how="left", on=["pesticide_key", "crop_key"], validate="one_to_one")
    p2["g_day_national"] = p2["crop_key"].map(national).fillna(0.0)
    p2["n_states_top_fifth"] = p2["crop_key"].map(reach).fillna(0).astype(int)
    p2["diet_status"] = p2["crop_key"].map(dict(zip(crop_map["crop_key"], crop_map["status"])))
    p2["basket_split"] = p2["crop_key"].isin(split)
    p2 = p2.sort_values(["pesticide_key", "crop_key"], ignore_index=True)

    # --- P3 tables
    detail = intake.copy()
    for column in ("adi_mg_kg_bw", "adi_source"):
        detail[column] = detail["residue_def_key"].map(info[column])
    order = ["residue_def_key", "scenario", "domain"]
    detail = detail.sort_values(order, ignore_index=True)
    wide = primary.pivot(index=["residue_def_key", "adi_mg_kg_bw", "adi_type", "adi_source"], columns="scenario",
                         values=["pct_adi_national", "pct_adi_max_state", "n_states_over100"])
    wide.columns = [f"{value}_{scenario}" for value, scenario in wide.columns]
    wide = wide.reset_index()
    over = wide[[c for c in wide.columns if c.startswith(("pct_adi_max_state", "pct_adi_national"))]].gt(100).any(axis=1)
    over100 = wide[over].sort_values("pct_adi_national_S1_codex_eu", ascending=False, ignore_index=True)

    return {
        "p1_hazard_profile": profile,
        "p2_reach": p2,
        "p3_tmdi_national": detail[detail["domain"].eq("national")].reset_index(drop=True),
        "p3_tmdi_state": detail[detail["domain"].ne("national")].reset_index(drop=True),
        "p3_over100": over100,
        "p3_sensitivity": sensitivity,
    }


def input_hashes(root: Path = ROOT) -> dict[str, str]:
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in INPUTS}


def main() -> None:
    outputs = build()
    for name, frame in outputs.items():
        frame.to_csv(ROOT / "outputs" / f"{name}.csv", index=False, lineterminator="\n", float_format="%.10g")
        print(name, len(frame))
    path = ROOT / "outputs" / "numbers.json"
    numbers = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    numbers["inputs"] = input_hashes()
    path.write_text(json.dumps(numbers, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
