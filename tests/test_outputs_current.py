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
