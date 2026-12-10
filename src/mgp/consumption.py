"""Crop-level consumption from survey item means."""

from __future__ import annotations

import math

import pandas as pd


COARSE_TOTALS = ["001", "002"]  # coarse grains, PDS and other sources
COARSE_GRAINS = ["115", "116", "117", "118", "120", "121"]  # jowar, bajra, maize, barley, small millets, ragi


def allocate_coarse_grains(hces_df: pd.DataFrame) -> pd.DataFrame:
    """Share the coarse grain recorded only as a total over the named grains, in each domain.

    Households that record named grains record them in full (their sum equals the total), so the shortfall
    of the named grains against items 001 and 002 comes from households that recorded the total alone.
    """
    keys = [c for c in ("domain", "State", "Sector") if c in hces_df]
    codes = hces_df["item_code"].astype(str).str.zfill(3)
    grams = pd.to_numeric(hces_df["g_day"])
    group = [hces_df[c].fillna("") for c in keys]
    total = grams.where(codes.isin(COARSE_TOTALS), 0.0).groupby(group).transform("sum")
    named = grams.where(codes.isin(COARSE_GRAINS), 0.0).groupby(group).transform("sum")
    factor = (total / named.where(named.gt(0))).clip(lower=1).fillna(1.0)
    return hces_df.assign(g_day=grams.where(~codes.isin(COARSE_GRAINS), grams * factor))


def build_crop_consumption(
    hces_df: pd.DataFrame, crop_map: pd.DataFrame, grouped: str = "split",
) -> pd.DataFrame:
    """Convert HCES item means to crop-level raw-commodity g/day means.

    Conversion factors align positionally with semicolon-separated item codes.
    Crop rows marked no_diet_data are retained at zero for every HCES domain.

    ``grouped`` sets the share of a survey basket that several crops use and
    none has to itself: "split" divides it equally (primary), "upper" gives
    each crop the whole basket, "zero" gives these crops nothing.
    """
    if grouped not in {"split", "upper", "zero"}:
        raise ValueError(f"Unknown grouped-basket rule {grouped!r}")
    required_hces = {"domain", "State", "state_name", "item_code", "g_day"}
    required_map = {"crop_key", "hces_item_codes", "raw_factor", "status"}
    if missing := required_hces - set(hces_df.columns):
        raise ValueError(f"HCES table lacks columns: {sorted(missing)}")
    if missing := required_map - set(crop_map.columns):
        raise ValueError(f"Crop map lacks columns: {sorted(missing)}")
    if crop_map["crop_key"].duplicated().any():
        raise ValueError("Crop map contains duplicate crop keys")

    hces = hces_df[hces_df["domain"].isin({"all_india", "state"})].copy()
    hces["item_code"] = hces["item_code"].astype(str).str.zfill(3)
    hces["g_day"] = pd.to_numeric(hces["g_day"], errors="raise")
    if not hces["g_day"].map(math.isfinite).all() or hces["g_day"].lt(0).any():
        raise ValueError("HCES mean consumption must be finite and nonnegative")

    domains = hces[["domain", "State", "state_name"]].drop_duplicates()
    results: list[pd.DataFrame] = []
    for row in crop_map.itertuples(index=False):
        if row.status == "no_diet_data":
            values = domains.assign(crop_key=row.crop_key, item_code="", g_day=0.0)
            results.append(values)
            continue

        codes = str(row.hces_item_codes).split(";") if row.hces_item_codes else []
        factors = str(row.raw_factor).split(";") if row.raw_factor else []
        if len(codes) != len(factors) or not codes:
            raise ValueError(f"{row.crop_key}: item codes and conversion factors must align")
        factor_values = [float(value) for value in factors]
        if any(not math.isfinite(value) or value <= 0 for value in factor_values):
            raise ValueError(f"{row.crop_key}: conversion factors must be positive and finite")

        mapping = pd.DataFrame({
            "item_code": [str(code).zfill(3) for code in codes],
            "raw_factor": factor_values,
        })
        converted = hces.merge(mapping, on="item_code", how="inner", validate="many_to_many")
        crop_values = converted.assign(_raw_g_day=converted["g_day"] * converted["raw_factor"])
        crop_values = crop_values.groupby(
            ["domain", "State", "state_name", "item_code"], as_index=False, dropna=False
        )["_raw_g_day"].sum().rename(columns={"_raw_g_day": "g_day"})
        crop_values["crop_key"] = row.crop_key
        results.append(crop_values)

    result = pd.concat(results, ignore_index=True)
    result["State"] = result["State"].fillna("")
    result["domain"] = result.apply(
        lambda row: "national" if row["domain"] == "all_india" else f"state:{row['State']}", axis=1
    )
    if result.duplicated(["domain", "State", "crop_key", "item_code"]).any():
        raise ValueError("Crop consumption is not unique by domain, State, crop and item")
    result["share"] = _basket_shares(result, crop_map, grouped)
    return result[["domain", "State", "state_name", "crop_key", "item_code", "g_day", "share"]]


def _is_family(crop_key: str) -> bool:
    """Group entries and "cucurbits" name a family of crops, not one crop."""
    return crop_key.startswith("group:") or crop_key == "cucurbits"


def _basket_shares(rows: pd.DataFrame, crop_map: pd.DataFrame, grouped: str) -> pd.Series:
    """Share of each survey item that a crop row may claim."""
    users: dict[str, list[str]] = {}
    owned: set[str] = set()
    for row in crop_map.itertuples(index=False):
        if row.status == "no_diet_data" or _is_family(row.crop_key):
            continue
        for code in str(row.hces_item_codes).split(";"):
            if row.status == "mapped":
                owned.add(code.zfill(3))
            else:
                users.setdefault(code.zfill(3), []).append(row.crop_key)
    split = {
        (crop, code): len(crops)
        for code, crops in users.items() if code not in owned and len(crops) > 1
        for crop in crops
    }
    share = {"split": lambda n: 1 / n, "upper": lambda n: 1.0, "zero": lambda n: 0.0}[grouped]
    return pd.Series(
        [share(split[key]) if key in split else 1.0 for key in zip(rows["crop_key"], rows["item_code"])],
        index=rows.index, dtype=float,
    )


def suppress_small_p90(frame: pd.DataFrame, minimum: int = 10) -> pd.DataFrame:
    """Blank the 90th percentile where it rests on fewer than ``minimum`` households."""
    result = frame.copy()
    result.loc[result["n_hh_consumers"] < minimum, "p90_g_day"] = float("nan")
    return result
