"""Write aggregate State/UT, sector and national food consumption estimates."""

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgp.consumption import suppress_small_p90  # noqa: E402
from mgp import hces  # noqa: E402


HCES_ARCHIVE = ROOT.parents[1] / "data_local" / "hces2023_24" / "HCES_Data_2023-24_Csv.zip"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=HCES_ARCHIVE)
    parser.add_argument("--items", type=Path, default=ROOT / "data" / "hces_items.csv")
    parser.add_argument("--state-codes", type=Path, default=ROOT / "data_raw" / "sources" / "hces_statecode.xlsx")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "hces_state_item.csv")
    options = parser.parse_args()

    items = hces.load_items(options.items)
    households = hces.read_households(options.archive)
    states = hces.load_state_names(options.state_codes)
    unknown_states = sorted(set(households["State"]) - states.keys())
    if unknown_states:
        raise ValueError(f"State codes missing from MoSPI tabulation map: {unknown_states}")
    unknown_sectors = sorted(set(households["Sector"]) - {"1", "2"})
    if unknown_sectors:
        raise ValueError(f"Unexpected HCES sector codes: {unknown_sectors}")

    estimates = hces.survey_domains(hces.read_food(options.archive), households, items)
    estimates["domain"] = "all_india"
    estimates.loc[estimates["State"].notna(), "domain"] = "state"
    estimates.loc[estimates["Sector"].notna(), "domain"] = "sector"
    estimates.loc[estimates[["State", "Sector"]].notna().all(axis=1), "domain"] = "state_sector"
    estimates["state_name"] = estimates["State"].map(states).fillna("All-India")
    estimates["sector_name"] = estimates["Sector"].map({"1": "rural", "2": "urban"}).fillna("all")
    estimates = estimates.merge(
        items[["item_code", "item_name", "unit_converted"]], on="item_code", validate="many_to_one"
    )
    columns = [
        "domain", "State", "state_name", "Sector", "sector_name", "item_code", "item_name",
        "g_day", "n_hh", "p90_g_day", "n_hh_consumers", "unit_converted",
    ]
    options.output.parent.mkdir(parents=True, exist_ok=True)
    estimates = suppress_small_p90(estimates)
    estimates.to_csv(options.output, columns=columns, index=False, lineterminator="\n")
    print(f"Wrote {len(estimates)} HCES aggregate estimates to {options.output}")


if __name__ == "__main__":
    main()
