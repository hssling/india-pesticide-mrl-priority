"""The study DAG and subset search for a minimal back-door adjustment set."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path
import re

import networkx as nx


def _read_dagitty(path: Path) -> nx.DiGraph:
    """Read the explicit node and directed-edge statements in the study DAG."""
    graph = nx.DiGraph()
    for line in path.read_text(encoding="utf-8").splitlines():
        statement = line.strip()
        if statement in {"", "dag {", "}"}:
            continue
        edge = re.fullmatch(r"(\w+)\s*->\s*(\w+)", statement)
        if edge:
            graph.add_edge(*edge.groups())
            continue
        node = re.fullmatch(r"(\w+)(?:\s*\[(.*)\])?", statement)
        if node is None:
            raise ValueError(f"Unsupported DAGitty statement {statement!r}")
        name, attrs = node.groups()
        graph.add_node(name)
        if attrs and 'estimated="true"' in attrs:
            graph.nodes[name]["estimated"] = True
    if not nx.is_directed_acyclic_graph(graph):
        raise ValueError("The study DAG contains a directed cycle")
    return nx.freeze(graph)


DAG = _read_dagitty(Path(__file__).resolve().parents[2] / "docs" / "dag.dagitty")


def adjustment_set(exposure: str, outcome: str) -> set[str]:
    """Return the first smallest set that blocks all back-door paths."""
    if exposure not in DAG or outcome not in DAG or exposure == outcome:
        raise ValueError("Exposure and outcome must be distinct nodes in the study DAG")

    candidates = sorted(set(DAG) - nx.descendants(DAG, exposure) - {exposure, outcome})
    backdoor = DAG.copy()
    backdoor.remove_edges_from(list(backdoor.out_edges(exposure)))
    for size in range(len(candidates) + 1):
        for subset in combinations(candidates, size):
            adjustment = set(subset)
            if nx.is_d_separator(backdoor, {exposure}, {outcome}, adjustment):
                return adjustment
    raise ValueError(f"No back-door adjustment set for {exposure!r} and {outcome!r}")
