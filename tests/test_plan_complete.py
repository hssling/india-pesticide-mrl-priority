from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_plan_complete() -> None:
    plan_path = ROOT / "docs" / "ANALYSIS_PLAN.md"
    assert plan_path.is_file(), "ANALYSIS_PLAN.md is missing"
    plan = plan_path.read_text(encoding="utf-8").casefold()

    for number, heading in enumerate(
        [
            "hazard profile",
            "dietary reach",
            "intake screen",
            "network structure",
            "state diet patterns",
            "multi-criteria priority",
            "causal diagram",
        ],
        start=1,
    ):
        assert f"p{number}" in plan and heading in plan

    required_ids = [
        "s0_law",
        "s1_codex_eu",
        "x_bw55",
        "x_adi_eu_first",
        "x_fill_maxfssai",
        "x_crop_specific",
        "x_unregistered",
        "x_def_differs_drop",
        "x_nodiet_impute",
        "x_grouped_upper",
        "x_grouped_zero",
        "x_rice_milled",
        "x_p90",
        "w_entropy",
        "w_rank_norm",
        "w_hazard_139",
        "d_datapoor_tier2",
    ]
    assert all(item in plan for item in required_ids)

    assert "tier 3" in plan and "tier 2" in plan and "tier 1" in plan and "data-poor" in plan
    assert "20261210" in plan
    assert "fluxapyroxad" in plan and "pilot" in plan
    assert "what the designer saw" in plan
    assert "theoretical maximum (screening) intake" in plan
    assert "exposure" in plan and "risk" in plan and "never used for tmdi" in plan
