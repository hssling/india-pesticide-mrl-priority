"""P4-P6 inputs: pair contributions, criteria, action matrix and the State matrix."""

from __future__ import annotations

import numpy as np
import pandas as pd

TIER_WEIGHTS = {"1": 1, "2": 2, "3": 3, "data_poor": 2}
TIER_WEIGHTS_139 = {"1": 1, "2": 3, "3": 9, "data_poor": 3}
CRITERIA = ["tier", "pct_adi", "reach", "n_products"]
PAIR = ["pesticide_key", "crop_key"]


def pair_contribution(limits: pd.DataFrame, cons: pd.DataFrame, adi: pd.DataFrame, bw: float) -> pd.DataFrame:
    """A pair's own national S1 %ADI: its limit x its crop's attributable grams.

    ``adi`` has one row per pesticide (column pesticide_keys). Pairs whose ADI is
    "not specified" contribute zero and are flagged low concern.
    """
    national = cons[cons["domain"].eq("national")]
    grams = (national["g_day"] * national["share"]).groupby(national["crop_key"]).sum()
    info = adi.set_index("pesticide_keys")
    result = limits[[*PAIR, "limit"]].copy()
    result["g_day"] = result["crop_key"].map(grams).fillna(0.0)
    value = pd.to_numeric(result["pesticide_key"].map(info["adi_mg_kg_bw"]), errors="coerce")
    result["low_concern"] = result["pesticide_key"].map(info["adi_type"]).eq("not_specified")
    factor = pd.to_numeric(result["pesticide_key"].map(info["cs2_factor"])).fillna(1.0) if "cs2_factor" in info else 1.0
    pct = 100 * result["limit"] * factor * result["g_day"] / (1000 * bw) / value
    result["pct_adi"] = pct.where(~result["low_concern"], 0.0)
    if result["pct_adi"].isna().any():
        raise ValueError("Pairs without a usable ADI or surrogate threshold")
    return result


def skewed_criteria(X: np.ndarray, threshold: float = 1.0) -> np.ndarray:
    """Columns whose moment skewness exceeds the threshold get log10(1 + x)."""
    centred = X - X.mean(axis=0)
    spread = np.sqrt((centred ** 2).mean(axis=0))
    skew = np.divide((centred ** 3).mean(axis=0), spread ** 3, out=np.zeros(X.shape[1]), where=spread > 0)
    return skew > threshold


def action_matrix(ranked: pd.DataFrame) -> pd.DataFrame:
    """Cross high priority (top fifth by score) with whether a limit can be adopted."""
    result = ranked.copy()
    cut = int(np.ceil(0.2 * len(result)))
    result["high_priority"] = result["score"].rank(ascending=False, method="min").le(cut)
    result["benchmark"] = result["s1_source"].ne("none")
    names = {
        (True, True): "quick win",
        (True, False): "high priority, needs residue data",
        (False, True): "lower priority, benchmark available",
        (False, False): "lower priority, no benchmark",
    }
    result["quadrant"] = [names[key] for key in zip(result["high_priority"], result["benchmark"])]
    return result


def state_matrix(cons: pd.DataFrame, crops: list[str]) -> pd.DataFrame:
    """State x commodity grams; crops measured by the same survey items form one column."""
    rows = cons[cons["domain"].str.startswith("state:") & cons["crop_key"].isin(crops)]
    items = rows.groupby("crop_key")["item_code"].agg(lambda codes: tuple(sorted(set(codes))))
    labels: dict[tuple, list[str]] = {}
    for crop, signature in items.items():
        labels.setdefault(signature, []).append(crop)
    columns = {}
    for members in labels.values():
        one = rows[rows["crop_key"].eq(members[0])]
        columns[" + ".join(sorted(members))] = one.groupby("domain")["g_day"].sum()
    return pd.DataFrame(columns).sort_index()[sorted(columns)]
