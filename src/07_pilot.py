"""Run the pre-freeze fluxapyroxad pilot and write State and national screening intake."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp.consumption import build_crop_consumption  # noqa: E402
from mgp.intake import scenario_limits, tmdi  # noqa: E402

PILOT_KEY = "fluxapyroxad"
BW_KG = 60.0
SCENARIOS = ("S0_law", "S1_codex_eu")
REGISTERED_CATEGORIES = {"registered_with_mrl", "registered_no_mrl"}
FOOD_STRATA = {"field_crop", "stored_product"}
OUTPUT_COLUMNS = [
    "pesticide_key", "scenario", "domain", "State", "state_name",
    "tmdi_mg_kg_bw_day", "pct_adi", "uncovered_share", "adi_type", "adi_source",
    "adi_mg_kg_bw_day", "n_registered_pairs", "n_uncovered_pairs", "n_no_diet_pairs",
    "intake_label",
]
INTAKE_LABEL = "theoretical maximum (screening) intake"


def count_no_diet_pairs(pairs: pd.DataFrame, no_diet: set[str]) -> int:
    return int(pairs["crop_key"].isin(no_diet).sum())


def run_pilot(root: Path = ROOT) -> pd.DataFrame:
    """Compute S0/S1 fluxapyroxad TMDI for national and State HCES domains only."""
    data = root / "data"
    pairs = pd.read_csv(data / "study24" / "outputs" / "census_pairs.csv", dtype=str, keep_default_na=False)
    pairs = pairs[
        pairs["pesticide_key"].eq(PILOT_KEY)
        & pairs["category"].isin(REGISTERED_CATEGORIES)
        & pairs["stratum"].isin(FOOD_STRATA)
    ].copy()
    if pairs.empty:
        raise ValueError(f"No registered food pairs found for pilot {PILOT_KEY}")
    pairs["mrl_mg_kg"] = pd.to_numeric(pairs["mrl_mg_kg"], errors="coerce")

    benchmarks = pd.read_csv(data / "benchmarks.csv")
    defaults = pd.read_csv(data / "study24" / "outputs" / "q7_defaults.csv")
    adi_all = pd.read_csv(data / "pesticide_adi.csv", dtype=str, keep_default_na=False)
    adi = adi_all[adi_all["pesticide_keys"].str.split(";").map(lambda keys: PILOT_KEY in keys)].copy()
    if len(adi) != 1:
        raise ValueError(f"Expected one ADI definition for {PILOT_KEY}, found {len(adi)}")

    hces = pd.read_csv(root / "outputs" / "hces_state_item.csv", dtype=str, keep_default_na=False)
    crop_map = pd.read_csv(data / "crop_diet_map.csv", dtype=str, keep_default_na=False)
    consumption = build_crop_consumption(hces, crop_map)
    pilot_crops = set(pairs["crop_key"])
    consumption = consumption[consumption["crop_key"].isin(pilot_crops)].copy()

    metadata = pairs.groupby("crop_key").agg(
        n_registered_pairs=("pesticide_key", "size"),
        n_uncovered_pairs=("category", lambda values: int(values.eq("registered_no_mrl").sum())),
    )
    no_diet = set(crop_map.loc[crop_map["status"].eq("no_diet_data"), "crop_key"])
    results = []
    for scenario in SCENARIOS:
        limits = scenario_limits(pairs, benchmarks, defaults, scenario)
        intake = tmdi(limits, consumption, adi, bw=BW_KG)
        for row in intake.itertuples(index=False):
            if row.residue_def_key != adi.iloc[0]["residue_def_key"]:
                continue
            state = "" if row.domain == "national" else str(row.domain).removeprefix("state:")
            name_rows = consumption.loc[consumption["domain"].eq(row.domain), ["State", "state_name"]]
            name_rows = name_rows[name_rows["State"].eq(state)]
            state_name = "All-India" if row.domain == "national" else (
                name_rows["state_name"].iloc[0] if not name_rows.empty else ""
            )
            results.append({
                "pesticide_key": PILOT_KEY,
                "scenario": scenario,
                "domain": row.domain,
                "State": state,
                "state_name": state_name,
                "tmdi_mg_kg_bw_day": row.tmdi_mg_kg_bw,
                "pct_adi": row.pct_adi,
                "uncovered_share": row.uncovered_share,
                "adi_type": row.adi_type,
                "adi_source": adi.iloc[0]["adi_source"],
                "adi_mg_kg_bw_day": float(adi.iloc[0]["adi_mg_kg_bw"]),
                "n_registered_pairs": int(metadata["n_registered_pairs"].sum()),
                "n_uncovered_pairs": int(metadata["n_uncovered_pairs"].sum()),
                "n_no_diet_pairs": count_no_diet_pairs(pairs, no_diet),
                "intake_label": INTAKE_LABEL,
            })

    output = pd.DataFrame(results, columns=OUTPUT_COLUMNS)
    output = output.sort_values(["scenario", "domain", "State"], ignore_index=True)
    if len(output) != 2 * (1 + 36):
        raise ValueError(f"Expected 2 scenarios x (national + 36 States), found {len(output)} rows")
    if output.duplicated(["scenario", "domain", "State"]).any():
        raise ValueError("Pilot result has duplicate scenario/domain rows")
    for column in ("tmdi_mg_kg_bw_day", "pct_adi"):
        values = pd.to_numeric(output[column], errors="coerce")
        if values.isna().any() or not values.map(math.isfinite).all() or values.lt(0).any():
            raise ValueError(f"Pilot {column} must be finite and nonnegative")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "pilot_fluxapyroxad.csv")
    args = parser.parse_args()
    result = run_pilot()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output, index=False, lineterminator="\n")
    national = result[result["domain"].eq("national")]
    print(f"Wrote {len(result)} pilot rows for {PILOT_KEY}; {result['State'].nunique() - 1} States plus national.")
    print(national[["scenario", "tmdi_mg_kg_bw_day", "pct_adi", "adi_type", "adi_source"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
