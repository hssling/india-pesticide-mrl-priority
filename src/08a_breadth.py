"""Number of registered products carrying each pesticide-crop claim.

Uses study 24's name maps (lmc.names, tag v1.0.1) on the pinned label claims,
so pesticide and crop keys are the census keys. Needs the study 24 repository
beside this one; the result is committed as data/registration_breadth.csv.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STUDY24 = ROOT.parent / "india-pesticide-label-mrl-census"
sys.path.insert(0, str(STUDY24 / "src"))


def main() -> None:
    for name in ("crop_map.csv", "pesticide_synonyms.csv"):
        pinned = (ROOT / "data" / "study24" / "data" / name).read_bytes()
        used = (STUDY24 / "data" / name).read_bytes()
        if hashlib.sha256(pinned).digest() != hashlib.sha256(used).digest():
            raise ValueError(f"Study 24 {name} differs from the pinned copy")
    from lmc.analyses import apply_corrections
    from lmc.census import prepare_claims

    options = {"dtype": str, "keep_default_na": False}
    raw = pd.read_csv(ROOT / "data" / "study24" / "outputs" / "label_claims_raw.csv", **options)
    corrections = pd.read_csv(ROOT / "data" / "study24" / "data" / "corrections.csv", **options)
    mrls = pd.read_csv(STUDY24 / "outputs" / "mrl_as_at_2026-09-30.csv", **options)
    raw, _ = apply_corrections(raw, mrls, corrections)
    claims = prepare_claims(raw).merge(raw[["row_id", "product_raw"]], on="row_id", how="left")
    breadth = (claims.groupby(["pesticide_key", "crop_key"])["product_raw"].nunique()
               .rename("n_products").reset_index())
    breadth.to_csv(ROOT / "data" / "registration_breadth.csv", index=False, lineterminator="\n")
    print(f"Wrote {len(breadth)} claim breadths (max {breadth.n_products.max()} products)")


if __name__ == "__main__":
    main()
