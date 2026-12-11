"""Scenario limits and theoretical maximum (screening) intake."""

import re

import numpy as np
import pandas as pd

_PAIR_KEYS = ["pesticide_key", "crop_key"]
_LIMIT_COLUMNS = [*_PAIR_KEYS, "limit", "limit_source"]
_INTAKE_COLUMNS = [
    "domain", "residue_def_key", "tmdi_mg_kg_bw", "pct_adi", "uncovered_share", "adi_type",
]
_BENCHMARK_SOURCES = {"codex_commodity", "codex_group", "eu"}
_UNCOVERED_SOURCES = {*_BENCHMARK_SOURCES, "default", "none"}


def scenario_limits(
    pairs: pd.DataFrame, benchmarks: pd.DataFrame, defaults: pd.DataFrame, scenario: str,
) -> pd.DataFrame:
    """Assign limits to the selected pairs using the census and benchmark tables."""
    if scenario not in {"S0_law", "S1_codex_eu"}:
        raise ValueError(f"Unknown scenario {scenario!r}")

    legal_column = "mrl_mg_kg" if "mrl_mg_kg" in pairs else "limit"
    pairs = pairs.rename(columns={legal_column: "fssai_limit"})
    pairs = pairs.assign(_uncovered=_uncovered(pairs).fillna(pairs["fssai_limit"].isna()))
    limits = pairs[[*_PAIR_KEYS, "fssai_limit", "_uncovered"]].merge(
        defaults[[*_PAIR_KEYS, "applicable_limit"]], on=_PAIR_KEYS, how="left",
        validate="one_to_one",
    )
    uncovered = limits["_uncovered"]
    legal_limit = pd.to_numeric(limits["fssai_limit"])
    legal_default = pd.to_numeric(limits["applicable_limit"])
    limits["limit"] = legal_limit.where(~uncovered, legal_default)
    limits["limit_source"] = np.where(uncovered, "default", "fssai")
    invalid = limits["limit"].isna() | ~np.isfinite(limits["limit"]) | limits["limit"].lt(0)
    if invalid.any():
        keys = limits.loc[invalid, _PAIR_KEYS].to_dict("records")
        raise ValueError(f"Missing or invalid S0 limit for {keys}")

    if scenario == "S1_codex_eu":
        columns = [*_PAIR_KEYS, "s1_limit", "s1_source"]
        columns += [c for c in ("eu_loq_flag", "basis_factor") if c in benchmarks]
        limits = limits.merge(
            benchmarks[columns], on=_PAIR_KEYS, how="left", validate="one_to_one",
        )
        uncovered = limits["_uncovered"]
        candidate = pd.to_numeric(limits["s1_limit"])
        if "basis_factor" in limits:  # restate a milled-rice limit per gram of paddy equivalent
            factor = pd.to_numeric(limits["basis_factor"]).fillna(1.0)
            candidate = candidate * factor.where(limits["s1_source"].str.startswith("codex").fillna(False), 1.0)
        usable = (
            uncovered & limits["s1_source"].isin(_BENCHMARK_SOURCES)
            & candidate.notna() & np.isfinite(candidate) & candidate.ge(0)
        )
        if "eu_loq_flag" in limits:
            eu_at_loq = limits["s1_source"].eq("eu") & limits["eu_loq_flag"].eq(True).fillna(False)
            usable &= ~eu_at_loq
        limits.loc[uncovered, "limit_source"] = "none"
        limits["limit"] = limits["limit"].where(~usable, candidate)
        limits.loc[usable, "limit_source"] = limits.loc[usable, "s1_source"]

    return limits[_LIMIT_COLUMNS]


def tmdi(
    pairs: pd.DataFrame, cons: pd.DataFrame, adi: pd.DataFrame, bw: float,
) -> pd.DataFrame:
    """Compute daily intake and percentages by domain and residue definition.

    ``cons`` has domain, crop_key and g_day (raw-commodity equivalent), and
    optionally item_code (the survey item behind the row) and share (the part
    of that item the crop may claim; default 1).

    The uncovered fraction uses the pair's uncovered flag, census category,
    or scenario limit source. A zero total or an unclassified positive amount
    gives a missing fraction. TTC values supplied by the ADI build take
    precedence over the fallback based on IRAC groups 1A and 1B.
    """
    if not np.isfinite(bw) or bw <= 0:
        raise ValueError("Body weight must be positive and finite")
    if pairs.empty or cons.empty:
        return pd.DataFrame(columns=_INTAKE_COLUMNS)

    members, definitions = _adi_definitions(adi)
    amounts = pairs[_PAIR_KEYS + ["limit"]].assign(_uncovered=_uncovered(pairs))
    amounts = amounts.merge(members, on="pesticide_key", how="left", validate="many_to_one")
    amounts["residue_def_key"] = amounts["residue_def_key"].fillna(amounts["pesticide_key"])

    diets = cons.copy()
    if "item_code" not in diets:
        diets["item_code"] = diets["crop_key"]
    if "share" not in diets:
        diets["share"] = 1.0
    diets = diets[["domain", "crop_key", "item_code", "g_day", "share"]]
    amounts = amounts.merge(diets[["domain"]].drop_duplicates(), how="cross")
    amounts = amounts.merge(diets, on=["domain", "crop_key"], how="left")
    amounts["item_code"] = amounts["item_code"].replace("", np.nan).fillna(amounts["crop_key"])
    limits = pd.to_numeric(amounts["limit"])
    grams = pd.to_numeric(amounts["g_day"]).fillna(0)
    shares = pd.to_numeric(amounts["share"]).fillna(1.0)
    invalid_limits = limits.isna() | ~np.isfinite(limits) | limits.lt(0)
    invalid_diet = ~np.isfinite(grams) | grams.lt(0) | ~shares.between(0, 1)
    if (invalid_limits | invalid_diet).any():
        raise ValueError("Limits and consumption must be finite and nonnegative, shares within 0-1")
    amounts["share"] = shares
    # limit x raw-equivalent grams if this pair took the whole survey item
    amounts["_full"] = limits * grams / (1000 * bw)
    if "cs2_factor" in adi:  # limits in mg CS2 restated as mg parent compound
        factor = pd.to_numeric(adi.set_index("residue_def_key")["cs2_factor"])
        amounts["_full"] *= amounts["residue_def_key"].map(factor).fillna(1.0)

    totals = _fill_items(amounts).rename("tmdi_mg_kg_bw").reset_index()
    keys = ["domain", "residue_def_key"]
    covered = _fill_items(amounts[amounts["_uncovered"].eq(False).fillna(False)])
    unclassified = amounts["_full"].gt(0) & amounts["_uncovered"].isna()
    unknown = unclassified.groupby([amounts[key] for key in keys]).any()
    index = pd.MultiIndex.from_frame(totals[keys])
    totals["_covered"] = covered.reindex(index).fillna(0).to_numpy()
    totals["_unknown"] = unknown.reindex(index).fillna(False).to_numpy()
    totals = totals.merge(definitions, on="residue_def_key", how="left", validate="many_to_one")
    totals["adi_type"] = totals["adi_type"].fillna("none")
    denominator = totals["adi_mg_kg_bw"]
    denominator = denominator.mask(totals["adi_type"].eq("none") & denominator.isna(), 0.0015)
    totals["pct_adi"] = 100 * totals["tmdi_mg_kg_bw"] / denominator.where(denominator.gt(0))
    total = totals["tmdi_mg_kg_bw"]
    # Share of the total that would vanish if only covered uses remained.
    known_share = total.gt(0) & ~totals["_unknown"]
    totals["uncovered_share"] = (1 - totals["_covered"] / total.where(known_share)).clip(0, 1)
    return totals[_INTAKE_COLUMNS]


def _fill_items(amounts: pd.DataFrame) -> pd.Series:
    """Intake per domain and definition, counting each survey item at most once.

    Within an item, uses are filled from the highest limit x factor down. A
    crop can take at most its share of the item, and the item at most 1.
    """
    keys = ["domain", "residue_def_key", "item_code"]
    # Members of one residue definition on one crop are a single claim.
    claims = amounts.sort_values("_full", ascending=False, kind="stable")
    claims = claims.drop_duplicates([*keys, "crop_key"])
    before = claims.groupby(keys, sort=False)["share"].cumsum() - claims["share"]
    taken = np.minimum(claims["share"], (1 - before).clip(lower=0))
    return (claims["_full"] * taken).groupby(
        [claims["domain"], claims["residue_def_key"]], sort=False
    ).sum()


def _uncovered(pairs: pd.DataFrame) -> pd.Series:
    if "uncovered" in pairs:
        return pairs["uncovered"].astype("boolean")
    if "category" in pairs:
        return pairs["category"].astype("string").eq("registered_no_mrl")
    if "limit_source" in pairs:
        return pairs["limit_source"].isin(_UNCOVERED_SOURCES).astype("boolean")
    return pd.Series(pd.NA, dtype="boolean", index=pairs.index)


def _adi_definitions(adi: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    definitions = adi[["residue_def_key", "adi_mg_kg_bw", "adi_type"]].copy()
    definitions["adi_type"] = definitions["adi_type"].fillna("none")
    values = pd.to_numeric(adi["adi_mg_kg_bw"])
    values = values.where(np.isfinite(values) & values.gt(0))
    ttc = 0.0015
    if "irac_group" in adi:
        ttc = np.where(adi["irac_group"].isin({"1A", "1B"}), 0.0003, ttc)
    no_adi = definitions["adi_type"].eq("none")
    values = values.mask(no_adi & values.isna(), ttc)
    definitions["adi_mg_kg_bw"] = values.mask(definitions["adi_type"].eq("not_specified"))

    keys = adi["pesticide_keys"].map(
        lambda value: re.split(r"[;,|]", value) if isinstance(value, str) else value
    )
    members = adi[["residue_def_key"]].assign(pesticide_key=keys).explode("pesticide_key")
    members["pesticide_key"] = members["pesticide_key"].astype("string").str.strip()
    members = members.dropna(subset=["pesticide_key"]).drop_duplicates()
    return members, definitions
