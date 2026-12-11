"""Full-data intake runs (P1-P3) and the transformations behind each sensitivity."""

from __future__ import annotations

import math

import pandas as pd

from mgp.consumption import build_crop_consumption
from mgp.intake import scenario_limits, tmdi

SCENARIOS = ("S0_law", "S1_codex_eu")
FOOD_STRATA = {"field_crop", "stored_product"}
RICE_ITEMS = {"061", "101", "102", "103", "105", "106"}
# Study 24 shared definitions whose other names have no registered food use of
# their own; they join the definition only when unregistered uses are added.
SHARED_MEMBERS = {"benomyl": "carbendazim", "maneb": "mancozeb", "nabam": "mancozeb",
                  "methamidophos": "acephate", "ferbam": "ziram"}


def paddy_limit_benchmarks(benchmarks: pd.DataFrame) -> pd.DataFrame:
    """The registered approach: the paddy "Rice" limit applied to paddy-equivalent rice."""
    rice = benchmarks["crop_key"].eq("rice")
    return benchmarks.assign(s1_limit=benchmarks["paddy_limit"].where(rice, benchmarks["s1_limit"]),
                             basis_factor=1.0)


def unadjusted_benchmarks(benchmarks: pd.DataFrame) -> pd.DataFrame:
    """Published limits with no basis conversion (for use with a milled-rice diet)."""
    return benchmarks.assign(basis_factor=1.0)


def is_family(crop_key: str) -> bool:
    return crop_key.startswith("group:") or crop_key == "cucurbits"


def crop_totals(cons: pd.DataFrame) -> pd.DataFrame:
    """Raw-equivalent g/day attributable to each crop in each domain."""
    grams = cons["g_day"] * cons["share"]
    return (cons.assign(g_day=grams).groupby(["domain", "crop_key"], as_index=False)["g_day"].sum())


def state_reach(totals: pd.DataFrame, individual_crops: list[str]) -> dict[str, int]:
    """Number of States/UTs where each crop is in the top fifth of mapped crops."""
    states = totals[totals["domain"].str.startswith("state:")]
    size = math.ceil(0.2 * len(individual_crops))
    reach = dict.fromkeys(totals["crop_key"].unique(), 0)
    for _, rows in states.groupby("domain"):
        values = rows.set_index("crop_key")["g_day"]
        bar = values.reindex(individual_crops).fillna(0).nlargest(size).min()
        for crop in values[(values > 0) & (values >= bar)].index:
            reach[crop] += 1
    return reach


def eu_first_adi(adi: pd.DataFrame, eu: pd.DataFrame) -> pd.DataFrame:
    """Replace each definition's ADI by the lowest EU ADI of its members, if any."""
    numeric = eu[pd.to_numeric(eu["adi_mg_kg_bw"], errors="coerce").gt(0)]
    values = dict(zip(numeric["pesticide_keys"], pd.to_numeric(numeric["adi_mg_kg_bw"])))
    result = adi.copy()
    for index, row in result.iterrows():
        found = [values[key] for key in str(row["pesticide_keys"]).split(";") if key in values]
        if found:
            result.loc[index, "adi_mg_kg_bw"] = min(found)
            result.loc[index, "adi_source"] = "eu"
            if row["adi_type"] != "group":
                result.loc[index, "adi_type"] = "numeric"
    return result


def fill_max_fssai(limits: pd.DataFrame, census: pd.DataFrame) -> pd.DataFrame:
    """Give pairs without a benchmark the pesticide's highest Indian limit on any crop."""
    highest = (census.assign(value=pd.to_numeric(census["mrl_mg_kg"], errors="coerce"))
               .groupby("pesticide_key")["value"].max())
    result = limits.copy()
    fill = result["pesticide_key"].map(highest)
    use = result["limit_source"].eq("none") & fill.gt(result["limit"])
    result.loc[use, "limit"] = fill[use]
    return result


def milled_rice_map(crop_map: pd.DataFrame) -> pd.DataFrame:
    """Apply rice limits to milled rice: no conversion back to paddy."""
    result = crop_map.copy()
    for index, row in result.iterrows():
        codes = str(row["hces_item_codes"]).split(";")
        factors = str(row["raw_factor"]).split(";")
        if RICE_ITEMS & set(codes):
            result.loc[index, "raw_factor"] = ";".join(
                "1" if code in RICE_ITEMS else factor for code, factor in zip(codes, factors)
            )
    return result


def chilli_factor_map(crop_map: pd.DataFrame, factor: float) -> pd.DataFrame:
    """Convert dry chillies (item 256) to fresh equivalent with another factor, in the chilli row only."""
    result = crop_map.copy()
    for index, row in result[result["crop_key"].eq("chilli")].iterrows():
        codes = str(row["hces_item_codes"]).split(";")
        factors = str(row["raw_factor"]).split(";")
        result.loc[index, "raw_factor"] = ";".join(
            f"{factor:g}" if code == "256" else old for code, old in zip(codes, factors))
    return result


def p90_means(hces: pd.DataFrame) -> pd.DataFrame:
    """Use consumers' 90th percentile in place of the mean where it is published."""
    result = hces.copy()
    mean = pd.to_numeric(result["g_day"])
    p90 = pd.to_numeric(result["p90_g_day"], errors="coerce")
    result["g_day"] = p90.fillna(mean)
    return result


def impute_no_diet(cons: pd.DataFrame, crop_map: pd.DataFrame, groups: dict[str, str]) -> pd.DataFrame:
    """Give crops without diet data the median of mapped crops in their Codex group."""
    missing = set(crop_map.loc[crop_map["status"].eq("no_diet_data"), "crop_key"])
    donors = crop_totals(cons[~cons["crop_key"].isin(missing)])
    donors = donors[~donors["crop_key"].map(is_family)]
    donors = donors.assign(group=donors["crop_key"].map(groups))
    medians = donors.dropna(subset=["group"]).groupby(["domain", "group"])["g_day"].median()
    result = cons.copy()
    for index in result.index[result["crop_key"].isin(missing)]:
        key = (result.at[index, "domain"], groups.get(result.at[index, "crop_key"]))
        if key in medians.index:
            result.at[index, "g_day"] = medians[key]
    return result


def run_scenarios(
    pairs: pd.DataFrame, benchmarks: pd.DataFrame, defaults: pd.DataFrame, cons: pd.DataFrame,
    adi: pd.DataFrame, bw: float = 60.0, adjust=None,
) -> pd.DataFrame:
    """TMDI for both scenarios; ``adjust`` may rewrite the S1 limits."""
    results = []
    for scenario in SCENARIOS:
        limits = scenario_limits(pairs, benchmarks, defaults, scenario)
        if adjust is not None and scenario == "S1_codex_eu":
            limits = adjust(limits)
        intake = tmdi(limits, cons, adi, bw)
        results.append(intake.assign(scenario=scenario))
    return pd.concat(results, ignore_index=True)


def definition_summary(intake: pd.DataFrame, adi: pd.DataFrame) -> pd.DataFrame:
    """One row per definition and scenario: national and State figures."""
    keys = ["residue_def_key", "scenario"]
    national = intake[intake["domain"].eq("national")].set_index(keys)
    states = intake[intake["domain"].str.startswith("state:")]
    result = national[["tmdi_mg_kg_bw", "pct_adi", "uncovered_share"]].rename(
        columns={"tmdi_mg_kg_bw": "tmdi_national", "pct_adi": "pct_adi_national",
                 "uncovered_share": "uncovered_share_national"})
    grouped = states.groupby(keys)["pct_adi"]
    result["pct_adi_max_state"] = grouped.max()
    result["n_states_over100"] = states.assign(over=states["pct_adi"].gt(100)).groupby(keys)["over"].sum()
    info = adi.drop_duplicates("residue_def_key").set_index("residue_def_key")
    result = result.reset_index()
    for column in ("adi_mg_kg_bw", "adi_type", "adi_source"):
        result[column] = result["residue_def_key"].map(info[column])
    return result.sort_values(keys, ignore_index=True)
