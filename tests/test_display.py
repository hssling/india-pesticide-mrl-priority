"""Display tables must agree with the analysis outputs they summarise."""
import runpy
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def display():
    return runpy.run_path(str(ROOT / "src" / "10_display.py"))


def test_table1_totals_match_the_hazard_profile(display):
    table = display["table1"]().set_index("Hazard tier")
    profile = pd.read_csv(ROOT / "outputs" / "p1_hazard_profile.csv", dtype={"tier": str})
    total = table.loc["All"]
    assert total["Pesticides"] == 226 and total["Uncovered pairs"] == 915
    assert total["Residue definitions"] == profile["residue_def_key"].nunique()
    parts = table.drop(index="All")
    assert (parts.sum() == total).all()


def test_stored_tables_are_current(display):
    for name, build in (("table1", display["table1"]), ("table2", display["table2"]),
                        ("p5_state_gap", display["state_values"])):
        stored = pd.read_csv(ROOT / "outputs" / f"{name}.csv", dtype={"code": str, "Hazard tier": str})
        pd.testing.assert_frame_equal(stored, build().reset_index(drop=True), check_dtype=False)


def test_every_state_has_one_tile(display):
    assert sorted(display["state_values"]()["code"]) == sorted(display["TILES"])


FIGURES = ("figure_network", "figure_states", "figure_actions", "figure_dag", "figure_biplot", "figure_smaa")


def test_figures_meet_journal_artwork_rules(display):
    """Target journal: Arial or Helvetica lettering of 8-12 pt, at most 174 mm wide and 234 mm high at final size."""
    import matplotlib.pyplot as plt
    from matplotlib.text import Text

    seen = {}

    def inspect(figure, name):
        figure.canvas.draw()
        texts = [t for t in figure.findobj(Text) if t.get_text().strip() and t.get_visible()]
        box = figure.get_tightbbox(figure.canvas.get_renderer())
        pad = 2 * plt.rcParams["savefig.pad_inches"]
        seen[name] = (min(t.get_fontsize() for t in texts), max(t.get_fontsize() for t in texts),
                      {t.get_fontfamily()[0] for t in texts}, (box.width + pad) * 25.4, (box.height + pad) * 25.4)
        plt.close(figure)

    scope = display["figure_states"].__globals__
    original = scope["_save"]
    scope["_save"] = inspect
    try:
        for draw in FIGURES:
            display[draw]()
    finally:
        scope["_save"] = original
    assert len(seen) == len(FIGURES)
    wrong = {name: values for name, values in seen.items()
             if not (values[0] >= 8 and values[1] <= 12 and values[2] == {"Arial"} and values[3] <= 174.5
                     and values[4] <= 234)}
    assert not wrong, wrong


def test_figures_are_saved_as_vector_and_high_resolution_files(display, tmp_path):
    import matplotlib.pyplot as plt

    scope = display["_save"].__globals__
    original = scope["FIG"]
    scope["FIG"] = tmp_path
    try:
        figure, axis = plt.subplots(figsize=(2, 2))
        axis.plot([0, 1], [0, 1])
        display["_save"](figure, "probe")
    finally:
        scope["FIG"] = original
    assert {p.suffix for p in tmp_path.iterdir()} == {".png", ".svg", ".eps", ".tif"}
