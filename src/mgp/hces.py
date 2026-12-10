"""Estimate HCES 2023-24 food consumption from the original survey archive."""

from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import numpy as np
import pandas as pd


HOUSEHOLD_KEY = ["FSU_Serial_No", "Second_Stage_Stratum_No", "Sample_Household_No"]
DOMAINS = (("State", "Sector"), ("State",), ("Sector",), ())
FOOD_MEMBER = "LEVEL - 05 ( Sec 5  6).csv"
HOUSEHOLD_MEMBER = "LEVEL - 03.csv"
QUANTITY = "Total_Consumption_Quantity"
HOUSEHOLD_SIZE = "HH_Size_FDQ"
ITEM_COLUMNS = ["item_code", "item_name", "section", "recall_days", "unit", "kg_per_unit"]
CODE_DTYPES = {column: "string" for column in ["State", "Sector", *HOUSEHOLD_KEY]}


def _member(archive: ZipFile, filename: str) -> str:
    matches = [name for name in archive.namelist() if PurePosixPath(name).name == filename]
    if len(matches) != 1:
        raise ValueError(f"Expected one HCES archive member called {filename}, found {len(matches)}")
    return matches[0]


def read_households(path: Path | str) -> pd.DataFrame:
    """Read Level 03, including every sampled household in the FDQ denominator."""
    with ZipFile(path) as archive, archive.open(_member(archive, HOUSEHOLD_MEMBER)) as source:
        return pd.read_csv(
            source, usecols=[*CODE_DTYPES, HOUSEHOLD_SIZE, "Multiplier"], dtype=CODE_DTYPES
        )


def read_food(path: Path | str, chunksize: int = 500_000) -> Iterable[pd.DataFrame]:
    """Yield selected Level 05 columns without extracting survey records to disk."""
    with ZipFile(path) as archive, archive.open(_member(archive, FOOD_MEMBER)) as source:
        yield from pd.read_csv(
            source,
            usecols=[*CODE_DTYPES, "Item_Code", QUANTITY, "Multiplier"],
            dtype={**CODE_DTYPES, "Item_Code": "string"},
            chunksize=chunksize,
        )


def load_state_names(path: Path | str) -> dict[str, str]:
    """Use source state codes (st) and the published tabulation names (astn)."""
    states = pd.read_excel(path, sheet_name="tabulation_state", usecols=["st", "astn"], dtype=str)
    return states.set_index(states["st"].str.zfill(2), verify_integrity=True)["astn"].to_dict()


def load_items(path: Path | str) -> pd.DataFrame:
    """Read the questionnaire dictionary with three-digit item codes as strings."""
    items = pd.read_csv(
        path,
        dtype={"item_code": "string", "section": "string"},
        keep_default_na=False,
        na_values={"kg_per_unit": [""]},
    )
    if not set(ITEM_COLUMNS) <= set(items):
        raise ValueError("HCES item dictionary is missing required columns")
    codes = items["item_code"]
    if not codes.str.fullmatch(r"[0-9]{3}").fillna(False).all() or codes.duplicated().any():
        raise ValueError("HCES item codes must be unique three-digit strings")
    return items


def _households(hh: pd.DataFrame) -> pd.DataFrame:
    if hh[HOUSEHOLD_KEY].isna().any(axis=None) or hh.duplicated(HOUSEHOLD_KEY).any():
        raise ValueError("Level 03 household keys must be complete and unique")
    if not np.isfinite(hh[[HOUSEHOLD_SIZE, "Multiplier"]]).all(axis=None) or (
        hh[[HOUSEHOLD_SIZE, "Multiplier"]] <= 0
    ).any(axis=None):
        raise ValueError("Level 03 requires positive household sizes and multipliers")
    return hh.assign(
        household_row=np.arange(len(hh), dtype="int32"),
        person_weight=hh["Multiplier"] / 100 * hh[HOUSEHOLD_SIZE],
    ).set_index("household_row")


def _item_factors(items: pd.DataFrame) -> pd.Series:
    available = items["kg_per_unit"].notna()
    items = items.loc[available].set_index("item_code", verify_integrity=True)
    factors = items["kg_per_unit"] * 1000 / items["recall_days"]
    if not np.isfinite(factors).all() or (factors <= 0).any():
        raise ValueError("HCES mass and recall conversion factors must be positive")
    return factors


def _consumption(
    food: pd.DataFrame | Iterable[pd.DataFrame],
    households: pd.DataFrame,
    factors: pd.Series,
    known_codes: pd.Series | None = None,
) -> Iterable[pd.DataFrame]:
    household_rows = households.reset_index()[[*HOUSEHOLD_KEY, "household_row", "Multiplier"]]
    for chunk in (food,) if isinstance(food, pd.DataFrame) else food:
        codes = chunk["Item_Code"].astype("string")
        if known_codes is not None:
            unknown = codes[~codes.isin(known_codes)].unique().tolist()
            if unknown:
                raise ValueError(f"Level 05 has undocumented item codes: {unknown}")
        selected = codes.isin(factors.index)
        records = chunk.loc[selected, [*HOUSEHOLD_KEY, QUANTITY, "Multiplier"]].copy()
        quantities = records[QUANTITY].dropna()
        if not np.isfinite(quantities).all() or (quantities < 0).any():
            raise ValueError("Level 05 quantities must be finite and nonnegative")
        records["item_code"] = codes[selected]
        records = records.loc[records[QUANTITY] > 0].merge(
            household_rows, on=HOUSEHOLD_KEY, how="left", suffixes=("", "_hh")
        )
        if records["household_row"].isna().any():
            raise ValueError("Level 05 contains food records without a Level 03 household")
        if records["Multiplier"].ne(records["Multiplier_hh"]).any():
            raise ValueError("Level 05 and Level 03 multipliers disagree for a household")
        yield pd.DataFrame({
            "household_row": records["household_row"].astype("int32"),
            "item_code": records["item_code"].astype("int16"),
            "household_g_day": records[QUANTITY] * records["item_code"].map(factors),
        })


def _domain_grid(households: pd.DataFrame, factors: pd.Series, by: list[str]) -> pd.DataFrame:
    if tuple(by) not in DOMAINS:
        raise ValueError(f"Unsupported HCES domain: {by}")
    if by:
        domains = households.groupby(by, as_index=False).agg(
            person_weight=("person_weight", "sum"), n_hh=("person_weight", "size")
        )
    else:
        domains = pd.DataFrame({
            "person_weight": [households["person_weight"].sum()], "n_hh": [len(households)]
        })
    codes = pd.DataFrame({"item_code": factors.index.astype("int16")})
    return domains.merge(codes, how="cross")


def _weighted_amount(
    consumption: pd.DataFrame, households: pd.DataFrame, by: list[str]
) -> pd.DataFrame:
    records = consumption.join(households[[*by, "Multiplier"]], on="household_row")
    records["weighted_g_day"] = records["household_g_day"] * records["Multiplier"] / 100
    return records.groupby([*by, "item_code"], as_index=False)["weighted_g_day"].sum()


def _mean_result(
    amounts: Iterable[pd.DataFrame], grid: pd.DataFrame, by: list[str]
) -> pd.DataFrame:
    keys = [*by, "item_code"]
    parts = list(amounts)
    if parts:
        numerator = pd.concat(parts).groupby(keys, as_index=False)["weighted_g_day"].sum()
        grid = grid.merge(numerator, on=keys, how="left", validate="one_to_one")
    else:
        grid = grid.assign(weighted_g_day=0.0)
    grid["g_day"] = grid["weighted_g_day"].fillna(0) / grid["person_weight"]
    return _format_result(grid, by)


def _format_result(result: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    result["item_code"] = result["item_code"].astype("string").str.zfill(3)
    return result[[*by, "item_code", "g_day", "n_hh"]].sort_values(
        [*by, "item_code"], ignore_index=True
    )


def per_capita_g_day(
    food: pd.DataFrame | Iterable[pd.DataFrame],
    hh: pd.DataFrame,
    items: pd.DataFrame,
    by: list[str],
) -> pd.DataFrame:
    """Divide weighted household grams/day by weighted people in each survey domain."""
    households = _households(hh)
    factors = _item_factors(items)
    grid = _domain_grid(households, factors, by)
    amounts = (
        _weighted_amount(chunk, households, by) for chunk in _consumption(food, households, factors)
    )
    return _mean_result(amounts, grid, by)


def weighted_quantile(x, w, q: float) -> float:
    """Return the first value whose cumulative positive weight reaches q."""
    values = np.asarray(x, dtype=float)
    weights = np.asarray(w, dtype=float)
    if values.ndim != 1 or values.shape != weights.shape:
        raise ValueError("Values and weights must be one-dimensional and the same length")
    if not 0 <= q <= 1:
        raise ValueError("Quantile must be between zero and one")
    if not np.isfinite(values).all() or not np.isfinite(weights).all() or (weights < 0).any():
        raise ValueError("Values and nonnegative weights must be finite")
    positive = weights > 0
    if not positive.any():
        return float("nan")
    values = values[positive]
    weights = weights[positive]
    order = np.argsort(values, kind="stable")
    cumulative = np.cumsum(weights[order])
    return float(values[order[np.searchsorted(cumulative, q * cumulative[-1])]])


def _consumer_totals(chunks: Iterable[pd.DataFrame]) -> pd.DataFrame:
    parts = list(chunks)
    if not parts:
        return pd.DataFrame({
            "item_code": pd.Series(dtype="int16"),
            "household_row": pd.Series(dtype="int32"),
            "household_g_day": pd.Series(dtype=float),
        })
    totals = pd.concat(parts, ignore_index=True)
    keys = ["item_code", "household_row"]
    if totals.duplicated(keys).any():
        totals = totals.groupby(keys, as_index=False)["household_g_day"].sum()
    return totals


def _p90_result(
    consumption: pd.DataFrame, households: pd.DataFrame, grid: pd.DataFrame, by: list[str]
) -> pd.DataFrame:
    result = []
    group_columns = [*by, "item_code"]
    records = consumption.join(households[[*by, HOUSEHOLD_SIZE, "person_weight"]], on="household_row")
    records["person_g_day"] = records["household_g_day"] / records[HOUSEHOLD_SIZE]
    for key, group in records.groupby(group_columns, sort=False):
        domain = key if by else (key[0],)
        p90 = weighted_quantile(group["person_g_day"], group["person_weight"], 0.90)
        result.append((*domain, p90, len(group)))
    quantiles = pd.DataFrame(result, columns=[*group_columns, "g_day", "n_hh"])
    result = grid[group_columns].merge(quantiles, on=group_columns, how="left", validate="one_to_one")
    result["n_hh"] = result["n_hh"].fillna(0).astype(int)
    return _format_result(result, by)


def p90_g_day(
    food: pd.DataFrame | Iterable[pd.DataFrame],
    hh: pd.DataFrame,
    items: pd.DataFrame,
    by: list[str],
) -> pd.DataFrame:
    """Estimate the person-weighted P90 among households that consumed each item.

    Each household member is assigned household grams/day divided by FDQ size.
    The count is consuming sample households. P90 is undefined with zero consumers.
    """
    households = _households(hh)
    factors = _item_factors(items)
    grid = _domain_grid(households, factors, by)
    consumption = _consumer_totals(_consumption(food, households, factors))
    return _p90_result(consumption, households, grid, by)


def survey_domains(
    food: Iterable[pd.DataFrame], hh: pd.DataFrame, items: pd.DataFrame
) -> pd.DataFrame:
    """Build all four aggregate domains with one pass over the food archive."""
    households = _households(hh)
    factors = _item_factors(items)
    consumption = _consumer_totals(_consumption(food, households, factors, items["item_code"]))
    aggregates = []
    for domain in DOMAINS:
        by = list(domain)
        grid = _domain_grid(households, factors, by)
        mean = _mean_result([_weighted_amount(consumption, households, by)], grid, by)
        p90 = _p90_result(consumption, households, grid, by).rename(
            columns={"g_day": "p90_g_day", "n_hh": "n_hh_consumers"}
        )
        aggregates.append(mean.merge(p90, on=[*by, "item_code"], validate="one_to_one"))
    return pd.concat(aggregates, ignore_index=True)
