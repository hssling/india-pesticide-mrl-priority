"""Committed results must equal a fresh run on the recorded inputs."""

import io
import json
import runpy
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def intake_run():
    namespace = runpy.run_path(str(ROOT / "src" / "08_intake_run.py"))
    return namespace, namespace["build"](ROOT)


def _round_trip(frame):
    return pd.read_csv(io.StringIO(frame.to_csv(index=False, float_format="%.10g")))


def test_intake_inputs_are_unchanged(intake_run):
    namespace, _ = intake_run
    recorded = json.loads((ROOT / "outputs" / "numbers.json").read_text(encoding="utf-8"))["inputs"]
    assert namespace["input_hashes"](ROOT) == recorded, "inputs changed: rerun src/08_intake_run.py"


def test_intake_outputs_are_current(intake_run):
    _, outputs = intake_run
    for name, frame in outputs.items():
        saved = pd.read_csv(ROOT / "outputs" / f"{name}.csv")
        pd.testing.assert_frame_equal(saved, _round_trip(frame), check_dtype=False, rtol=1e-8)


@pytest.fixture(scope="module")
def priority_run():
    namespace = runpy.run_path(str(ROOT / "src" / "09_network_pca_mcda.py"))
    return namespace, namespace["build"](ROOT)


def test_priority_inputs_are_unchanged(priority_run):
    namespace, _ = priority_run
    recorded = json.loads((ROOT / "outputs" / "numbers.json").read_text(encoding="utf-8"))["inputs_p4_p6"]
    assert namespace["input_hashes"](ROOT) == recorded, "inputs changed: rerun src/09_network_pca_mcda.py"


def test_priority_outputs_are_current(priority_run):
    _, outputs = priority_run
    for name, frame in outputs.items():
        saved = pd.read_csv(ROOT / "outputs" / f"{name}.csv")
        pd.testing.assert_frame_equal(saved, _round_trip(frame), check_dtype=False, rtol=1e-8)


def test_rice_paddy_basis_and_consumption_weighting_are_reported():
    from pathlib import Path

    import pandas as pd

    out = Path(__file__).resolve().parents[1] / "outputs"
    assert "X_rice_paddy" in set(pd.read_csv(out / "p3_sensitivity.csv")["sensitivity"])
    assert "X_rice_paddy" in set(pd.read_csv(out / "p6_methods_agreement.csv")["comparison"])
    assert "hazard_consumption" in set(pd.read_csv(out / "p4_cover.csv")["measure"])


def test_review_sensitivities_are_reported():
    from pathlib import Path

    import pandas as pd

    out = Path(__file__).resolve().parents[1] / "outputs"
    assert {"X_bw50", "X_chilli7"} <= set(pd.read_csv(out / "p3_sensitivity.csv")["sensitivity"])
    agreement = pd.read_csv(out / "p6_methods_agreement.csv").set_index("comparison")
    assert {"X_chilli7", "X_no_surrogate"} <= set(agreement.index)
    assert agreement.at["X_no_surrogate", "n_pairs"] < agreement.at["vikor", "n_pairs"]
