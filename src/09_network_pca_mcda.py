"""P4-P6: regulatory network, State diet patterns, multi-criteria priority and action matrix."""

from __future__ import annotations

import hashlib
import json
import runpy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.stats import kendalltau, rankdata
from sklearn.metrics import silhouette_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp import mcda, network, runs  # noqa: E402
from mgp.consumption import allocate_coarse_grains, build_crop_consumption  # noqa: E402
from mgp.intake import scenario_limits  # noqa: E402
from mgp.pca import state_pca  # noqa: E402
from mgp.priority import (  # noqa: E402
    CRITERIA, PAIR, TIER_WEIGHTS, TIER_WEIGHTS_139, action_matrix, pair_contribution,
    skewed_criteria, state_matrix,
)

BW_KG = 60.0
SEED = 20261210
MIN_HOUSEHOLDS = 1000
INPUTS = [
    "data/study24/outputs/census_pairs.csv", "data/study24/outputs/q7_defaults.csv",
    "data/codex_crop_groups.csv", "data/benchmarks.csv", "data/crop_diet_map.csv",
    "data/pesticide_hazard.csv", "data/pesticide_adi.csv", "data/registration_breadth.csv",
    "outputs/hces_state_item.csv", "outputs/p2_reach.csv",
]


def _per_pesticide_adi(adi: pd.DataFrame) -> pd.DataFrame:
    long = adi.assign(pesticide_keys=adi["pesticide_keys"].str.split(";")).explode("pesticide_keys")
    return long[["pesticide_keys", "adi_mg_kg_bw", "adi_type", "adi_source", "cs2_factor"]]


def _score(table: pd.DataFrame, method: str = "topsis", weights=None) -> np.ndarray:
    """Larger is higher priority for every method returned here."""
    X = table[CRITERIA].to_numpy(dtype=float)
    benefit = np.ones(len(CRITERIA), bool)
    w = np.ones(len(CRITERIA)) if weights is None else weights
    skew = skewed_criteria(X)
    logged = X.copy()
    logged[:, skew] = np.log10(1 + logged[:, skew])
    if method == "topsis":
        return mcda.topsis(X, w, benefit, skewed=skew)
    if method == "vikor":
        return -mcda.vikor(logged, w, benefit)
    if method == "saw":
        return mcda.saw(logged, w, benefit)
    if method == "entropy":
        return mcda.topsis(X, mcda.entropy_weights(logged), benefit, skewed=skew)
    if method == "rank_norm":
        return mcda.topsis(rankdata(X, axis=0), w, benefit)
    raise ValueError(method)


def _top(table: pd.DataFrame, score: np.ndarray, n: int = 20) -> set[tuple[str, str]]:
    order = table.assign(score=score).sort_values(["score", *PAIR], ascending=[False, True, True])
    return set(map(tuple, order.head(n)[PAIR].to_numpy()))


def build(root: Path = ROOT) -> dict[str, pd.DataFrame]:
    text = {"dtype": str, "keep_default_na": False}
    read = lambda name, **options: pd.read_csv(root / name, **options)  # noqa: E731
    census = read(INPUTS[0], **text)
    defaults = read(INPUTS[1])
    codex_groups = dict(zip(*read(INPUTS[2], **text)[["crop_key", "codex_group"]].to_numpy().T))
    benchmarks = read(INPUTS[3])
    crop_map = read(INPUTS[4], **text)
    hazard = read(INPUTS[5], **text).set_index("pesticide_key")
    adi = _per_pesticide_adi(read(INPUTS[6]))
    breadth = read(INPUTS[7])
    hces = allocate_coarse_grains(read(INPUTS[8], **text))
    reach = read(INPUTS[9])

    intake_run = runpy.run_path(str(ROOT / "src" / "08_intake_run.py"))
    pairs = intake_run["_food_pairs"](census, ("registered_no_mrl",))
    limits = scenario_limits(pairs, benchmarks, defaults, "S1_codex_eu")
    cons = build_crop_consumption(hces, crop_map)

    # --- criteria table, one row per uncovered pair
    def criteria(run_cons=cons, run_limits=limits) -> pd.DataFrame:
        table = pair_contribution(run_limits, run_cons, adi, BW_KG)
        table = table.merge(reach[[*PAIR, "n_states_top_fifth", "s1_source", "diet_status"]],
                            on=PAIR, how="left", validate="one_to_one")
        table = table.merge(breadth, on=PAIR, how="left", validate="one_to_one")
        table["tier_label"] = table["pesticide_key"].map(hazard["tier"])
        table["tier"] = pd.to_numeric(table["tier_label"], errors="coerce")
        table["reach"] = table["n_states_top_fifth"]
        table["adi_source"] = table["pesticide_key"].map(adi.set_index("pesticide_keys")["adi_source"])
        if table[["n_products", "reach"]].isna().any().any():
            raise ValueError("Missing criterion values")
        return table.sort_values(PAIR, ignore_index=True)

    table = criteria()
    assessed = table[table["tier_label"].ne("data_poor")].reset_index(drop=True)
    kept, dropped = mcda.drop_correlated(assessed, CRITERIA, 0.8)
    if dropped:
        raise ValueError(f"Correlated criteria {dropped}: apply the pre-specified drop rule")
    precaution = table.assign(tier=table["tier"].fillna(2)).reset_index(drop=True)

    # --- P6 ranking
    primary = _score(assessed)
    X = assessed[CRITERIA].to_numpy(dtype=float)
    smaa = mcda.smaa(X, np.ones(len(CRITERIA), bool), skewed=skewed_criteria(X), seed=SEED)
    topsis = assessed.assign(score=primary, p_top20=smaa["p_top"], smaa_mean_rank=smaa["mean_rank"])
    topsis["rank"] = topsis["score"].rank(ascending=False, method="min").astype(int)
    topsis = topsis.sort_values(["rank", *PAIR], ignore_index=True)

    base_top = _top(assessed, primary)
    agreement = []

    def compare(name: str, other: pd.DataFrame, score: np.ndarray, reference: np.ndarray, common: pd.DataFrame):
        merged = common[PAIR].assign(a=reference).merge(other[PAIR].assign(b=score), on=PAIR)
        agreement.append({"comparison": name, "n_pairs": len(merged),
                          "kendall_tau": kendalltau(merged["a"], merged["b"]).statistic,
                          "top20_overlap": len(base_top & _top(other, score))})

    for method in ("vikor", "saw", "entropy", "rank_norm"):
        compare(method, assessed, _score(assessed, method), primary, assessed)
    compare("D_datapoor_tier2", precaution, _score(precaution), primary, assessed)
    with_adi = assessed[assessed["adi_source"].ne("ttc")].reset_index(drop=True)
    compare("X_no_surrogate", with_adi, _score(with_adi), primary, assessed)
    variants = {
        "X_grouped_upper": build_crop_consumption(hces, crop_map, grouped="upper"),
        "X_grouped_zero": build_crop_consumption(hces, crop_map, grouped="zero"),
        "X_rice_milled": build_crop_consumption(hces, runs.milled_rice_map(crop_map)),
        "X_p90": build_crop_consumption(runs.p90_means(hces), crop_map),
        "X_chilli7": build_crop_consumption(hces, runs.chilli_factor_map(crop_map, 7)),
    }
    def s1_limits(run_bench):
        return scenario_limits(pairs, run_bench, defaults, "S1_codex_eu")

    # rice sensitivities change the limits, not only the diet
    other_limits = {"X_rice_milled": s1_limits(runs.unadjusted_benchmarks(benchmarks)),
                    "X_rice_paddy": s1_limits(runs.paddy_limit_benchmarks(benchmarks))}
    variants["X_rice_paddy"] = cons
    for name, run_cons in variants.items():
        other = criteria(run_cons, other_limits.get(name, limits))
        other = other[other["tier_label"].ne("data_poor")].reset_index(drop=True)
        compare(name, other, _score(other), primary, assessed)

    weights = pd.DataFrame({"criterion": CRITERIA, "equal": 0.25,
                            "entropy": mcda.entropy_weights(np.where(skewed_criteria(X), np.log10(1 + X), X)),
                            "log_transformed": skewed_criteria(X)})

    matrix = action_matrix(topsis)

    # pesticide level: worst tier, summed contribution, widest reach, all claims
    grouped = assessed.groupby("pesticide_key")
    pesticides = pd.DataFrame({
        "tier": grouped["tier"].max(), "pct_adi": grouped["pct_adi"].sum(), "reach": grouped["reach"].max(),
        "n_products": grouped["n_products"].sum(), "n_uncovered_pairs": grouped.size(),
        "adi_source": grouped["adi_source"].first(),
    }).reset_index()
    pesticides["score"] = _score(pesticides)
    pesticides["rank"] = pesticides["score"].rank(ascending=False, method="min").astype(int)
    pesticides = pesticides.sort_values(["rank", "pesticide_key"], ignore_index=True)

    # --- P4 network
    def graph_for(tier_weights):
        weighted = table[[*PAIR]].assign(
            weight=table["tier_label"].map(tier_weights) * table["pct_adi"],
            codex_group=table["crop_key"].map(codex_groups).fillna(""))
        return weighted, network.build_bipartite(weighted)

    hubs, covers, community_rows = [], [], []
    for weighting, tier_weights in (("W_primary", TIER_WEIGHTS), ("W_hazard_139", TIER_WEIGHTS_139)):
        weighted, graph = graph_for(tier_weights)
        ranked = network.hubs(graph, top=graph.number_of_nodes())
        for kind in ("pesticide", "crop"):
            top = ranked[ranked["kind"].eq(kind)].head(10)
            hubs.append(top.assign(node=[node[1] for node in top["node"]], weighting=weighting))
        counts = weighted.assign(weight=1.0)
        for measure, frame in (("hazard_weighted_intake", weighted), ("pair_count", counts)):
            cover = network.greedy_cover(frame, targets=(0.5, 0.8))
            covers.append(cover.assign(
                pesticide=[decision[0] for decision in cover["decision"]],
                codex_group=[decision[1] for decision in cover["decision"]],
                measure=measure, weighting=weighting).drop(columns="decision"))
        if weighting == "W_primary":  # a weight that does not depend on the size of the foreign limit
            grams = table[PAIR].merge(reach[[*PAIR, "g_day_national"]], on=PAIR, how="left", validate="one_to_one")
            eaten = weighted.assign(weight=table["tier_label"].map(tier_weights).to_numpy()
                                    * grams["g_day_national"].to_numpy())
            cover = network.greedy_cover(eaten, targets=(0.5, 0.8))
            covers.append(cover.assign(
                pesticide=[decision[0] for decision in cover["decision"]],
                codex_group=[decision[1] for decision in cover["decision"]],
                measure="hazard_consumption", weighting=weighting).drop(columns="decision"))
        partition = network.communities(graph, seed=SEED)
        community_rows += [
            {"node": node[1], "kind": node[0], "community": number, "weighting": weighting,
             "modularity": graph.graph["modularity"]}
            for node, number in sorted(partition.items())
        ]
    covers = pd.concat(covers, ignore_index=True)
    covers = covers[~(covers["weighting"].eq("W_hazard_139") & covers["measure"].eq("pair_count"))]

    # --- P5 State diet patterns
    households = hces[hces["domain"].eq("state")].drop_duplicates("State")
    households = households.set_index("State")["n_hh"].astype(int)
    crops = sorted(set(pairs["crop_key"]) - set(crop_map.loc[crop_map["status"].eq("no_diet_data"), "crop_key"]))
    crops = [crop for crop in crops if not runs.is_family(crop)]
    states = state_matrix(cons, crops)
    eligible = [d for d in states.index if households[d.removeprefix("state:")] >= MIN_HOUSEHOLDS]
    scores, loadings, n_keep = state_pca(states.loc[eligible])
    clusters, silhouette = np.ones(len(scores), int), np.nan
    if n_keep >= 1:
        tree = linkage(scores.to_numpy(), method="ward")
        options = {k: fcluster(tree, k, criterion="maxclust") for k in range(2, 7)}
        quality = {k: silhouette_score(scores.to_numpy(), labels) for k, labels in options.items()}
        best = max(quality, key=quality.get)
        clusters, silhouette = options[best], quality[best]
    names = hces.drop_duplicates("State").set_index("State")["state_name"]
    scores = scores.assign(cluster=clusters, silhouette=silhouette, n_components=n_keep)
    scores.insert(0, "state_name", [names[d.removeprefix("state:")] for d in scores.index])
    scores = scores.rename_axis("domain").reset_index()

    return {
        "p4_hubs": pd.concat(hubs, ignore_index=True),
        "p4_communities": pd.DataFrame(community_rows),
        "p4_cover": covers.reset_index(drop=True),
        "p5_pca_scores": scores,
        "p5_loadings": loadings.rename_axis("commodity").reset_index(),
        "p6_topsis": topsis,
        "p6_smaa": topsis[[*PAIR, "rank", "score", "p_top20", "smaa_mean_rank"]],
        "p6_weights": weights,
        "p6_methods_agreement": pd.DataFrame(agreement),
        "p6_action_matrix": matrix[[*PAIR, "rank", "score", "tier_label", "pct_adi", "adi_source",
                                    "s1_source", "high_priority", "benchmark", "quadrant"]],
        "p6_datapoor": table[table["tier_label"].eq("data_poor")].drop(columns="tier").reset_index(drop=True),
        "p6_pesticide_level": pesticides,
    }


def input_hashes(root: Path = ROOT) -> dict[str, str]:
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in INPUTS}


def main() -> None:
    for name, frame in build().items():
        frame.to_csv(ROOT / "outputs" / f"{name}.csv", index=False, lineterminator="\n", float_format="%.10g")
        print(name, len(frame))
    path = ROOT / "outputs" / "numbers.json"
    numbers = json.loads(path.read_text(encoding="utf-8"))
    numbers["inputs_p4_p6"] = input_hashes()
    path.write_text(json.dumps(numbers, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
