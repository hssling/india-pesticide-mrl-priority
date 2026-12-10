import math

import pandas as pd
import pytest


def test_bipartite_keeps_colliding_keys_in_separate_partitions():
    from mgp.network import build_bipartite

    pairs = pd.DataFrame(
        [("same", "same", 2), ("same", "same", 3)],
        columns=["pesticide_key", "crop_key", "weight"],
    )

    graph = build_bipartite(pairs)

    assert len(graph) == 2
    assert graph.number_of_edges() == 1
    pesticide, crop = ("pesticide", "same"), ("crop", "same")
    assert graph.nodes[pesticide]["bipartite"] == 0
    assert graph.nodes[crop]["bipartite"] == 1
    assert graph[pesticide][crop]["weight"] == 5


def test_hubs_are_ranked_by_degree_and_report_strength_and_betweenness():
    from mgp.network import build_bipartite, hubs

    pairs = pd.DataFrame(
        [("p1", "a", 2), ("p1", "b", 4)],
        columns=["pesticide_key", "crop_key", "weight"],
    )

    result = hubs(build_bipartite(pairs), top=1)

    assert result.to_dict("records") == [
        {"node": ("pesticide", "p1"), "kind": "pesticide", "degree": 2,
         "strength": 6, "betweenness": 1.0}
    ]


def test_communities_two_blocks():
    from mgp.network import build_bipartite, communities

    pairs = pd.DataFrame(
        [("p1", "a", 2), ("p1", "b", 2), ("p2", "c", 4), ("p2", "d", 4)],
        columns=["pesticide_key", "crop_key", "weight"],
    )
    graph = build_bipartite(pairs)

    membership = communities(graph)

    assert set(membership) == set(graph)
    assert len(set(membership.values())) == 2
    assert membership["pesticide", "p1"] == membership["crop", "a"] == membership["crop", "b"]
    assert membership["pesticide", "p2"] == membership["crop", "c"] == membership["crop", "d"]
    assert graph.graph["modularity"] == pytest.approx(4 / 9)
    assert communities(graph) == membership


def test_communities_report_undefined_modularity_for_zero_weight():
    from mgp.network import build_bipartite, communities

    pairs = pd.DataFrame(
        [("p1", "a", 0)], columns=["pesticide_key", "crop_key", "weight"],
    )
    graph = build_bipartite(pairs)

    assert set(communities(graph)) == set(graph)
    assert math.isnan(graph.graph["modularity"])


def test_greedy_cover_toy():
    from mgp.network import greedy_cover

    pairs = pd.DataFrame(
        [("p1", "b", "G2", 3), ("p1", "c", "G3", 2), ("p1", "a", "G1", 5)],
        columns=["pesticide_key", "crop_key", "codex_group", "weight"],
    )

    result = greedy_cover(pairs)

    assert result.to_dict("records") == [
        {"step": 1, "decision": ("p1", "G1"), "cum_share": 0.5},
        {"step": 2, "decision": ("p1", "G2"), "cum_share": 0.8},
    ]


def test_greedy_cover_counts_each_pair_once_across_overlapping_groups():
    from mgp.network import greedy_cover

    pairs = pd.DataFrame(
        [("p1", "a", "G1", 5), ("p1", "a", "G2", 5), ("p1", "b", "G1", 3),
         ("p1", "c", "G3", 2)],
        columns=["pesticide_key", "crop_key", "codex_group", "weight"],
    )

    result = greedy_cover(pairs, targets=(1.0,))

    assert result.to_dict("records") == [
        {"step": 1, "decision": ("p1", "G1"), "cum_share": 0.8},
        {"step": 2, "decision": ("p1", "G3"), "cum_share": 1.0},
    ]


def test_greedy_cover_keeps_unmapped_crops_in_separate_decisions():
    from mgp.network import greedy_cover

    pairs = pd.DataFrame(
        [("p1", "a", None, 2), ("p1", "b", "", 1)],
        columns=["pesticide_key", "crop_key", "codex_group", "weight"],
    )

    result = greedy_cover(pairs, targets=(1.0,))

    assert result["step"].tolist() == [1, 2]
    assert result["cum_share"].tolist() == pytest.approx([2 / 3, 1.0])
