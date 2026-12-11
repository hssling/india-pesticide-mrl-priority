"""Display items: Tables 1-2, Figures 1-3 and S1-S3."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch  # noqa: E402
from matplotlib.path import Path as MplPath  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

os.environ.setdefault("SOURCE_DATE_EPOCH", "1796947200")  # same bytes on each run: no clock in the EPS files

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp import dag, network  # noqa: E402
from mgp.priority import TIER_WEIGHTS  # noqa: E402

OUT = ROOT / "outputs"
FIG = OUT / "figures"
INK, MUTED, GRID = "#191919", "#666666", "#d9d9d9"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]  # validated reference order
OTHER = "#bdbdbd"
BLUES = ["#f2f2f2", "#b6d5f8", "#84b9f3", "#519ced", "#2370cd", "#0f4a96"]

plt.rcParams.update({
    "font.family": "Arial", "font.size": 8, "ps.fonttype": 42, "text.color": INK, "axes.labelcolor": INK,
    "axes.edgecolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "svg.fonttype": "none", "svg.hashsalt": "study25",
})

# (row, column) on a tile grid; a schematic, not a boundary map.
TILES = {
    "37": (0, 2), "01": (0, 1), "02": (1, 2), "03": (1, 1), "04": (1, 3), "05": (2, 3), "06": (2, 2),
    "07": (3, 2), "08": (3, 1), "09": (3, 3), "10": (3, 4), "11": (2, 5), "12": (2, 8), "13": (3, 8),
    "14": (4, 8), "15": (5, 7), "16": (5, 6), "17": (3, 6), "18": (3, 7), "19": (4, 5), "20": (4, 4),
    "21": (5, 4), "22": (5, 3), "23": (4, 2), "24": (4, 1), "25": (5, 1), "27": (5, 2), "28": (7, 3),
    "29": (7, 2), "30": (6, 1), "31": (9, 0), "32": (8, 2), "33": (8, 3), "34": (8, 4), "35": (8, 7),
    "36": (6, 3),
}
LABEL_OFFSETS = {"05": (3, 5), "02": (3, -8), "23": (-17, -11), "22": (6, -11)}
SHORT = {
    "01": "J&K", "02": "HP", "03": "PB", "04": "CH", "05": "UK", "06": "HR", "07": "DL", "08": "RJ",
    "09": "UP", "10": "BR", "11": "SK", "12": "AR", "13": "NL", "14": "MN", "15": "MZ", "16": "TR",
    "17": "ML", "18": "AS", "19": "WB", "20": "JH", "21": "OD", "22": "CG", "23": "MP", "24": "GJ",
    "25": "DNH-DD", "27": "MH", "28": "AP", "29": "KA", "30": "GA", "31": "LD", "32": "KL",
    "33": "TN", "34": "PY", "35": "A&N", "36": "TG", "37": "LA",
}

def _read(name: str, **options) -> pd.DataFrame:
    return pd.read_csv(OUT / f"{name}.csv", **options)

def _save(figure, name: str) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    figure.savefig(FIG / f"{name}.png", dpi=600, bbox_inches="tight", facecolor="white")
    figure.savefig(FIG / f"{name}.tif", dpi=600, bbox_inches="tight", facecolor="white",
                   pil_kwargs={"compression": "tiff_lzw"})
    figure.savefig(FIG / f"{name}.eps", bbox_inches="tight", facecolor="white", metadata={"CreationDate": None})
    figure.savefig(FIG / f"{name}.svg", bbox_inches="tight", facecolor="white", metadata={"Date": None})
    plt.close(figure)

def label_text(value: str) -> str:
    return value[:1].upper() + value[1:]

def table1() -> pd.DataFrame:
    profile = _read("p1_hazard_profile", dtype={"tier": str})
    sensitivity = _read("p3_sensitivity")
    s1 = sensitivity[sensitivity["sensitivity"].eq("primary") & sensitivity["scenario"].eq("S1_codex_eu")]
    s1 = s1.set_index("residue_def_key")
    # A definition shared by pesticides of different tiers counts once, under the highest.
    rank = profile["tier"].map({"data_poor": 0, "1": 1, "2": 2, "3": 3})
    highest = profile.assign(rank=rank).sort_values("rank").drop_duplicates("residue_def_key", keep="last")
    rows = []
    labels = {"3": "Tier 3", "2": "Tier 2", "1": "Tier 1", "data_poor": "Data-poor", "all": "All"}
    for tier, label in labels.items():
        group = profile if tier == "all" else profile[profile["tier"].eq(tier)]
        definitions = highest if tier == "all" else highest[highest["tier"].eq(tier)]
        figures = s1.reindex(definitions["residue_def_key"])
        has_adi = definitions["adi_source"].isin(["jmpr", "eu"])
        national = figures["pct_adi_national"].gt(100).to_numpy()
        state = (figures["pct_adi_national"].gt(100) | figures["n_states_over100"].gt(0)).to_numpy()
        rows.append({
            "Hazard tier": label,
            "Pesticides": len(group),
            "Uncovered pairs": int(group["n_uncovered_pairs"].sum()),
            "Residue definitions": len(definitions),
            "With JMPR or EU ADI": int(has_adi.sum()),
            "Surrogate threshold only": int((~has_adi).sum()),
            "Above 100% of ADI nationally": int((national & has_adi.to_numpy()).sum()),
            "Above 100% of ADI nationally or in a State": int((state & has_adi.to_numpy()).sum()),
            "Above surrogate threshold nationally or in a State": int((state & ~has_adi.to_numpy()).sum()),
        })
    return pd.DataFrame(rows)

def table2() -> pd.DataFrame:
    ranked = _read("p6_topsis", dtype={"tier_label": str}).head(20)
    return pd.DataFrame({
        "Rank": ranked["rank"],
        "Pesticide": ranked["pesticide_key"].map(label_text),
        "Crop": ranked["crop_key"].map(label_text),
        "TOPSIS score": ranked["score"].round(3),
        "Probability of top 20 (random weights)": ranked["p_top20"].round(2),
        "Hazard tier": ranked["tier_label"],
        "Share of ADI from this use, Codex/EU limit (%)": ranked["pct_adi"].round(1),
        "States/UTs where crop is in top fifth": ranked["reach"],
        "Registered products": ranked["n_products"],
        "Codex or EU limit available": np.where(ranked["s1_source"].eq("none"), "No", "Yes"),
    })

def _side_labels(axis, positions, nodes) -> None:
    """Hub names in two outer columns, spaced so they cannot collide."""
    xs, ys = (np.array([p[i] for p in positions.values()]) for i in (0, 1))
    order = sorted(nodes, key=lambda n: positions[n][0])
    gap = (ys.max() - ys.min()) / 13
    for side, group in ((-1, order[:len(order) // 2]), (1, order[len(order) // 2:])):
        x = (xs.min() if side < 0 else xs.max()) + side * 0.06 * (xs.max() - xs.min())
        previous = np.inf
        placed = []
        for node in sorted(group, key=lambda n: -positions[n][1]):
            previous = min(positions[node][1] + 0.5 * gap, previous - gap)
            placed.append((node, previous))
        for node, y in placed:
            axis.annotate(label_text(node[1]), positions[node], xytext=(x, y), textcoords="data",
                          ha="right" if side < 0 else "left", va="center", zorder=3,
                          fontsize=8,
                          fontweight="bold" if node[0] == "crop" else "normal",
                          arrowprops={"arrowstyle": "-", "color": MUTED, "lw": 0.4, "shrinkB": 3,
                                      "relpos": (1, 0.5) if side < 0 else (0, 0.5)})
    pad = 0.34 * (xs.max() - xs.min())
    axis.set_xlim(xs.min() - pad, xs.max() + pad)

def figure_network() -> None:
    topsis_all = pd.concat([_read("p6_topsis", dtype={"tier_label": str}),
                            _read("p6_datapoor", dtype={"tier_label": str})], ignore_index=True)
    weighted = topsis_all[["pesticide_key", "crop_key"]].assign(
        weight=topsis_all["tier_label"].map(TIER_WEIGHTS) * topsis_all["pct_adi"])
    graph = network.build_bipartite(weighted)
    communities = _read("p4_communities")
    communities = communities[communities["weighting"].eq("W_primary")]
    strength = dict(graph.degree(weight="weight"))
    community = {(row.kind, row.node): row.community for row in communities.itertuples()}
    totals = pd.Series({node: strength[node] for node in graph}).groupby(pd.Series(community)).sum()
    largest = list(totals.sort_values(ascending=False).head(5).index)
    colour = {number: SERIES[i] for i, number in enumerate(largest)}
    graph = graph.subgraph(max(nx.connected_components(graph), key=len))
    positions = nx.spring_layout(graph, seed=20261210, k=0.42, weight=None, iterations=200)

    figure = plt.figure(figsize=(6.45, 4.9))
    axis = figure.add_axes([0.0, 0.0, 0.66, 0.95])
    axis.set_axis_off()
    top_edge = max(d["weight"] for *_, d in graph.edges(data=True))
    for left, right, data in graph.edges(data=True):
        x, y = zip(positions[left], positions[right])
        axis.plot(x, y, color="#e2e2e2", lw=0.2 + 2.2 * (data["weight"] / top_edge) ** 0.5, zorder=1)
    for kind, marker in (("pesticide", "o"), ("crop", "s")):
        nodes = [node for node in graph if node[0] == kind]
        axis.scatter(*zip(*(positions[n] for n in nodes)), marker=marker, zorder=2,
                     s=[8 + 200 * (strength[n] / max(strength.values())) ** 0.5 for n in nodes],
                     c=[colour.get(community.get(n), OTHER) for n in nodes], edgecolors="white", linewidths=0.5)
    crops = sorted((n for n in graph if n[0] == "crop"), key=lambda n: -strength[n])[:6]
    pesticides = sorted((n for n in graph if n[0] == "pesticide"), key=lambda n: -strength[n])[:6]
    _side_labels(axis, positions, crops + pesticides)
    axis.scatter([], [], marker="o", c=OTHER, label="Pesticide")
    axis.scatter([], [], marker="s", c=OTHER, label="Crop (bold)")
    axis.legend(loc="lower left", frameon=False, fontsize=8)
    figure.text(0.0, 0.985, "(a)", fontsize=10, fontweight="bold", va="top")

    cover = _read("p4_cover")
    cover = cover[cover["weighting"].eq("W_primary")]
    inset = figure.add_axes([0.75, 0.52, 0.24, 0.38])
    for measure, colour_, style, label in (
            ("hazard_weighted_intake", SERIES[0], "-", "Hazard × ADI share"),
            ("hazard_consumption", SERIES[2], "--", "Hazard × quantity"),
            ("pair_count", SERIES[1], "-", "Number of uses")):
        line = cover[cover["measure"].eq(measure)]
        inset.plot(line["step"], 100 * line["cum_share"], color=colour_, ls=style, lw=1.8, label=label)
    for level in (50, 80):
        inset.axhline(level, color=GRID, lw=0.8, zorder=0)
    inset.set_xscale("log")
    inset.set_ylim(0, 100)
    inset.set_xlabel("Decisions (log scale)")
    inset.set_ylabel("Gap closed (%)")
    inset.set_title("(b)", loc="left", fontsize=10, fontweight="bold")
    inset.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.4, -0.34))
    _save(figure, "Fig1_network")

def state_values() -> pd.DataFrame:
    """Per State: definitions whose uncovered uses alone exceed the ADI (JMPR/EU only)."""
    detail = _read("p3_tmdi_state")
    s1 = detail[detail["scenario"].eq("S1_codex_eu") & detail["adi_source"].isin(["jmpr", "eu"])].copy()
    s1["uncovered_pct"] = s1["pct_adi"] * s1["uncovered_share"].fillna(0)
    counted = s1.assign(over=s1["uncovered_pct"].gt(100), over_total=s1["pct_adi"].gt(100))
    result = counted.groupby("domain").agg(n_uncovered_alone=("over", "sum"), n_all_uses=("over_total", "sum"))
    clusters = _read("p5_pca_scores")[["domain", "state_name", "cluster"]]
    result = result.reset_index().merge(clusters, on="domain", how="left")
    result["code"] = result["domain"].str.removeprefix("state:").astype(str).str.zfill(2)
    return result

def figure_states() -> None:
    values = state_values().set_index("code")
    figure, axis = plt.subplots(figsize=(6.2, 6.4))
    axis.set_axis_off()
    top = int(values["n_uncovered_alone"].max())
    edges = np.linspace(0, top, len(BLUES))
    for code, (row, column) in TILES.items():
        count = int(values.loc[code, "n_uncovered_alone"])
        shade = 0 if count == 0 else min(int(np.searchsorted(edges, count, side="left")), len(BLUES) - 1)
        axis.add_patch(plt.Rectangle((column, -row), 0.94, 0.94, color=BLUES[shade], lw=0))
        ink = "white" if shade >= 4 else INK
        axis.text(column + 0.47, -row + 0.60, SHORT[code], ha="center", va="center", color=ink,
                  fontsize=8, fontweight="bold")
        cluster = values.loc[code, "cluster"]
        suffix = "" if pd.isna(cluster) else f" · {'ABCDEF'[int(cluster) - 1]}"
        axis.text(column + 0.47, -row + 0.25, f"{count}{suffix}", ha="center", va="center", color=ink, fontsize=8)
    axis.set_xlim(-0.2, 9.2)
    axis.set_ylim(-9.1, 1.4)
    axis.set_aspect("equal")
    axis.add_patch(plt.Rectangle((3.05, 0.65), 0.9, 0.28, color=BLUES[0], lw=0))
    axis.text(3.5, 0.48, "0", ha="center", va="top", fontsize=8)
    low, slot = 1, 0
    for i in range(1, len(BLUES)):
        high = int(np.floor(edges[i]))
        if high < low:
            continue
        x = 4.0 + slot * 0.95
        axis.add_patch(plt.Rectangle((x, 0.65), 0.9, 0.28, color=BLUES[i], lw=0))
        axis.text(x + 0.45, 0.48, f"{low}-{high}" if high > low else f"{low}", ha="center", va="top", fontsize=8)
        low, slot = high + 1, slot + 1
    axis.text(3.05, 1.05, "Residue definitions above the ADI from uncovered uses alone", fontsize=8)
    _save(figure, "Fig2_state_tiles")

def figure_actions() -> None:
    matrix = _read("p6_action_matrix")
    figure, axis = plt.subplots(figsize=(6.1, 4.9))
    cut = matrix.loc[matrix["high_priority"], "score"].min()
    rng = np.random.default_rng(20261210)
    points = {}
    for position, (has, colour, marker) in enumerate(((True, SERIES[0], "o"), (False, SERIES[1], "D"))):
        group = matrix[matrix["benchmark"].eq(has)]
        x = position + rng.uniform(-0.33, 0.33, len(group))
        points.update(zip(group.index, zip(x, group["score"])))
        # hollow symbols: no acceptable daily intake, so the intake criterion rests on a surrogate threshold
        surrogate = group["adi_source"].eq("ttc").to_numpy()
        faint = tuple(1 - 0.6 * (1 - channel) for channel in matplotlib.colors.to_rgb(colour))
        axis.scatter(x[~surrogate], group["score"][~surrogate], s=9, color=faint, marker=marker, linewidths=0)
        axis.scatter(x[surrogate], group["score"][surrogate], s=11, facecolors="none", edgecolors=colour,
                     marker=marker, linewidths=0.7)
        high, low = group["high_priority"].sum(), (~group["high_priority"]).sum()
        axis.text(position, 1.03, f"{'Limit to assess' if has else 'Needs residue data'}: {high} uses",
                  ha="center", fontweight="bold", fontsize=9)
        axis.text(position, -0.045, f"Lower priority: {low} uses", ha="center", fontsize=8, color=MUTED)
    axis.axhline(cut, color=MUTED, lw=0.9, ls="--")
    axis.text(0.5, cut + 0.008, "top fifth of scores", ha="center", va="bottom", fontsize=8, color=MUTED)
    labelled = matrix[matrix["benchmark"]].sort_values("rank").head(8)
    for i, (index, row) in enumerate(labelled.iterrows()):
        axis.annotate(f"{label_text(row['pesticide_key'])}, {row['crop_key']}", points[index],
                      xytext=(0.52, 0.97 - 0.052 * i), fontsize=8, va="center",
                      arrowprops={"arrowstyle": "-", "color": "#9a9a9a", "lw": 0.5, "shrinkB": 3, "relpos": (0, 0.5)})
    axis.set_xticks([0, 1], ["Codex or EU limit available", "No limit to adopt"])
    axis.set_xlim(-0.45, 1.45)
    axis.set_ylim(-0.08, 1.09)
    axis.set_ylabel("Priority score (TOPSIS)")
    _save(figure, "Fig3_action_matrix")

def _box_edge(centre, towards, extent) -> tuple[float, float]:
    """Where the line from a box centre to another point leaves the box."""
    step = towards - centre
    limits = [(extent.width / 2) / abs(step[0]) if step[0] else np.inf,
              (extent.height / 2) / abs(step[1]) if step[1] else np.inf]
    return tuple(centre + step * min(1.0, 1.08 * min(limits)))

def figure_dag() -> None:
    layout = {
        "registration": (0, 3), "label_use": (1.1, 3), "off_label_use": (1.1, 4.2), "use_intensity": (2.1, 3.6),
        "residue_on_crop": (3.3, 3.6), "processing": (4.4, 4.2), "dietary_intake": (5.4, 3),
        "other_routes": (4.6, 5.4), "diet_pattern": (3.15, 2), "age": (4.7, 0.9), "tobacco": (6.1, 1.3),
        "ses": (2, 0.2), "health_outcome": (7.4, 3), "registry_coverage": (7.2, 0.4), "recorded_outcome": (8.6, 1.8),
    }
    names = {node: label_text(node.replace("_", " ")) for node in dag.DAG}
    names.update({"ses": "Socio-economic\nstatus", "dietary_intake": "Dietary\nintake",
                  "residue_on_crop": "Residue\non crop", "off_label_use": "Off-label\nuse",
                  "label_use": "Label\nuse", "health_outcome": "Health\noutcome",
                  "processing": "Processing and\nwashing", "other_routes": "Occupational and\nwater routes",
                  "registry_coverage": "Registry\ncoverage"})
    positions = {node: (x * 1.0, y * 0.8) for node, (x, y) in layout.items()}
    figure = plt.figure(figsize=(6.6, 4.6))
    axis = figure.add_axes([0, 0, 1, 1])
    axis.set_axis_off()
    axis.set_xlim(-1.0, 9.4)
    axis.set_ylim(-0.2, 4.5)
    boxes = {}
    for node, (x, y) in positions.items():
        estimated = node == "dietary_intake"
        boxes[node] = axis.text(x, y, names[node], ha="center", va="center", fontsize=8, zorder=2,
                                fontweight="bold" if estimated else "normal",
                                bbox={"boxstyle": "round,pad=0.35", "fc": "#cce3fd" if estimated else "white",
                                      "ec": SERIES[0] if estimated else MUTED, "lw": 1.4 if estimated else 0.8})
    figure.canvas.draw()
    to_data = axis.transData.inverted()
    extents = {node: box.get_bbox_patch().get_window_extent().transformed(to_data) for node, box in boxes.items()}
    for left, right in dag.DAG.edges():
        start, end = np.array(positions[left], float), np.array(positions[right], float)
        if (left, right) == ("ses", "other_routes"):  # a straight arrow would cross other boxes
            tail, head = extents[left], extents[right]
            path = MplPath([(tail.x0, positions[left][1]), (-1.7, 0.5), (-1.7, 4.3), (head.x0, positions[right][1])],
                        [MplPath.MOVETO, MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4])
            axis.add_patch(FancyArrowPatch(path=path, arrowstyle="-|>", color=MUTED, lw=0.7, mutation_scale=8,
                                           zorder=3))
            continue
        axis.annotate("", xy=_box_edge(end, start, extents[right]), xytext=_box_edge(start, end, extents[left]),
                      zorder=3, arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 0.7, "shrinkA": 0,
                                            "shrinkB": 0, "mutation_scale": 8})
    _save(figure, "FigS1_dag")

def figure_biplot() -> None:
    scores, loadings = _read("p5_pca_scores"), _read("p5_loadings")
    figure, axis = plt.subplots(figsize=(6.0, 5.6))
    for number, marker in zip(sorted(scores["cluster"].unique()), ("o", "D", "^", "s", "v", "P")):
        group = scores[scores["cluster"].eq(number)]
        axis.scatter(group["PC1"], group["PC2"], c=SERIES[number - 1], marker=marker, s=26,
                     label=f"Cluster {'ABCDEF'[number - 1]}")
        for row in group.itertuples():
            code = row.domain.removeprefix("state:").zfill(2)
            axis.annotate(SHORT[code], (row.PC1, row.PC2), xytext=LABEL_OFFSETS.get(code, (3, 2)),
                          textcoords="offset points", fontsize=8)
    scale = 0.9 * np.abs(scores[["PC1", "PC2"]].to_numpy()).max()
    strongest = loadings.assign(length=np.hypot(loadings["PC1"], loadings["PC2"])).nlargest(10, "length")
    for row in strongest.itertuples():
        x, y = row.PC1 * scale, row.PC2 * scale
        axis.annotate("", xy=(x, y), xytext=(0, 0), arrowprops={"arrowstyle": "->", "color": MUTED, "lw": 0.7})
        name = row.commodity if len(row.commodity) < 22 else row.commodity.split(" + ")[0] + " group"
        axis.text(x * 1.09, y * 1.09 - (0.75 if row.commodity == "potato" else 0), name, fontsize=8,
                  color=MUTED, ha="right" if row.commodity == "black gram" else "center")
    axis.axhline(0, color=GRID, lw=0.7, zorder=0)
    axis.axvline(0, color=GRID, lw=0.7, zorder=0)
    axis.set_xlabel("First component")
    axis.set_ylabel("Second component")
    axis.legend(frameon=False, fontsize=8)
    _save(figure, "FigS2_pca_biplot")

def figure_smaa() -> None:
    ranked = _read("p6_topsis").sort_values(["p_top20", "score"], ascending=False).head(25)
    labels = [f"{label_text(r.pesticide_key)}, {r.crop_key}" for r in ranked.itertuples()]
    figure, axis = plt.subplots(figsize=(5.4, 5.8))
    positions = np.arange(len(ranked))
    axis.barh(positions, ranked["p_top20"], height=0.65, color=SERIES[0])
    for y, value in zip(positions, ranked["p_top20"]):
        axis.text(value + 0.01, y, f"{value:.2f}", va="center", fontsize=8)
    axis.set_yticks(positions, labels, fontsize=8, color=INK)
    axis.invert_yaxis()
    axis.set_xlim(0, 1.08)
    axis.set_xlabel("Probability of ranking in the top 20 across random criterion weights")
    _save(figure, "FigS3_smaa")

def main() -> None:

    table1().to_csv(OUT / "table1.csv", index=False, lineterminator="\n")
    table2().to_csv(OUT / "table2.csv", index=False, lineterminator="\n")
    state_values().to_csv(OUT / "p5_state_gap.csv", index=False, lineterminator="\n")
    for draw in (figure_network, figure_states, figure_actions, figure_dag, figure_biplot, figure_smaa):
        draw()
    print(table1().to_string(index=False))

if __name__ == "__main__":
    main()
