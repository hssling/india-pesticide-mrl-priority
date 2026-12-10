"""Weighted pesticide–crop networks and regulatory coverage curves."""

from __future__ import annotations

from collections import defaultdict
from math import fsum, isclose, isfinite, nan
import random
from threading import Lock

import igraph as ig
import networkx as nx
import pandas as pd


PAIR_COLUMNS = ["pesticide_key", "crop_key"]
HUB_COLUMNS = ["node", "kind", "degree", "strength", "betweenness"]
COVER_COLUMNS = ["step", "decision", "cum_share"]
_LEIDEN_LOCK = Lock()


def _weight(value: float) -> float:
    weight = float(value)
    if not isfinite(weight) or weight < 0:
        raise ValueError("Pair weights must be finite and non-negative")
    return weight


def build_bipartite(pairs: pd.DataFrame) -> nx.Graph:
    """Build an undirected graph keyed by (kind, key), summing repeated edges."""
    graph = nx.Graph()
    for pesticide, crop, weight in pairs[[*PAIR_COLUMNS, "weight"]].itertuples(index=False, name=None):
        left, right = ("pesticide", pesticide), ("crop", crop)
        graph.add_node(left, kind="pesticide", bipartite=0)
        graph.add_node(right, kind="crop", bipartite=1)
        previous = graph.get_edge_data(left, right, {}).get("weight", 0)
        graph.add_edge(left, right, weight=previous + _weight(weight))
    return graph


def hubs(G: nx.Graph, top: int = 10) -> pd.DataFrame:
    """Rank by degree, then strength, and report unweighted betweenness."""
    betweenness = nx.betweenness_centrality(G)
    strength = G.degree(weight="weight")
    records = [
        (node, kind, G.degree[node], strength[node], betweenness[node])
        for node, kind in G.nodes(data="kind")
    ]
    result = pd.DataFrame(records, columns=HUB_COLUMNS)
    return result.sort_values(
        ["degree", "strength", "betweenness", "node"], ascending=[False, False, False, True]
    ).head(top).reset_index(drop=True)


def communities(G: nx.Graph, seed: int = 20261210) -> dict[tuple[str, str], int]:
    """Return the weighted Leiden partition and set G.graph['modularity']."""
    nodes = sorted(G)
    node_ids = {node: i for i, node in enumerate(nodes)}
    edges = sorted((min(node_ids[u], node_ids[v]), max(node_ids[u], node_ids[v]), weight)
                   for u, v, weight in G.edges(data="weight", default=1))
    weights = [_weight(weight) for _, _, weight in edges]
    if not any(weights):
        G.graph["modularity"] = nan
        return node_ids

    graph = ig.Graph(n=len(nodes), edges=[(u, v) for u, v, _ in edges])
    # igraph uses a process-wide RNG. Serialise calls here and restore its Python default.
    with _LEIDEN_LOCK:
        ig.set_random_number_generator(random.Random(seed))
        try:
            partition = graph.community_leiden(objective_function="modularity", weights=weights)
        finally:
            ig.set_random_number_generator(random)
    G.graph["modularity"] = partition.modularity
    return dict(zip(nodes, partition.membership))


def greedy_cover(
    pairs: pd.DataFrame, unit: str = "pesticide_x_codexgroup", targets: tuple[float, ...] = (0.5, 0.8)
) -> pd.DataFrame:
    """Select decisions by newly covered weight through the highest target.

    A decision is a (pesticide, Codex group) tuple. Unmapped crops use a
    crop-specific decision. Use pesticide_x_crop for crop-level decisions.
    """
    if unit not in {"pesticide_x_codexgroup", "pesticide_x_crop"}:
        raise ValueError(f"Unknown decision unit {unit!r}")
    targets = tuple(targets)
    if any(not 0 <= target <= 1 for target in targets):
        raise ValueError("Coverage targets must be between zero and one")
    target = max(targets, default=0.0)
    if target == 0:
        return pd.DataFrame(columns=COVER_COLUMNS)

    columns = [*PAIR_COLUMNS, "weight"]
    if unit == "pesticide_x_codexgroup":
        columns.append("codex_group")
    pair_weights = {}
    decision_pairs = defaultdict(set)
    for pesticide, crop, weight, *groups in pairs[columns].itertuples(index=False, name=None):
        weight = _weight(weight)
        pair = (pesticide, crop)
        if pair_weights.setdefault(pair, weight) != weight:
            raise ValueError(f"Conflicting weights for pesticide–crop pair {pair!r}")
        if groups:
            group = groups[0]
            group = str(group).strip() if pd.notna(group) else ""
            decision = (pesticide, group or f"crop:{crop}")
        else:
            decision = pair
        decision_pairs[decision].add(pair)

    total = fsum(pair_weights.values())
    rows = []
    uncovered = set(pair_weights)
    covered_weight = 0.0
    while decision_pairs and total > 0:
        gains = {
            decision: fsum(pair_weights[pair] for pair in affected & uncovered)
            for decision, affected in decision_pairs.items()
        }
        decision = min(gains, key=lambda candidate: (-gains[candidate], candidate))
        gain = gains[decision]
        if gain == 0:
            break
        uncovered.difference_update(decision_pairs.pop(decision))
        covered_weight += gain
        share = min(covered_weight / total, 1.0)
        if isclose(share, target, rel_tol=1e-12):
            share = target
        rows.append((len(rows) + 1, decision, share))
        if share >= target:
            break
    return pd.DataFrame(rows, columns=COVER_COLUMNS)
