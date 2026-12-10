"""Archive sources and pin study 24 v1.0.1 inputs. Run from the repo root: python -I src/01_register_sources.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp import sources  # noqa: E402

STUDY24 = ROOT.parent / "india-pesticide-label-mrl-census"
FILES = ["outputs/census_pairs.csv", "outputs/census_S1_crop_specific.csv", "outputs/q4_codex.csv", "outputs/q7_defaults.csv", "outputs/q3_pesticides.csv",
         "outputs/q3_shared_definitions.csv", "outputs/label_claims_raw.csv", "outputs/names_crops.csv",
         "outputs/names_pesticides.csv", "data/codex_cxl.csv", "data/codex_pesticides.csv", "data/codex_pages.csv",
         "data/crop_map.csv", "data/corrections.csv", "data/pesticide_synonyms.csv"]

if __name__ == "__main__":
    reg = sources.register("data/source_seed.csv", "data_raw/sources", ROOT)
    reg.to_csv(ROOT / "data" / "source_register.csv", index=False)
    man = sources.pin_study24(STUDY24, "v1.0.1", FILES, "data_raw/codex", ROOT / "data" / "study24")
    man.to_csv(ROOT / "data" / "study24" / "MANIFEST.csv", index=False)
    print(reg[["source_id", "status"]].to_string(index=False))
    print(f"study 24 files pinned: {len(man)}")
