"""Fetch WHO JMPR database pages for the study pesticides and extract ADIs."""

from __future__ import annotations

import hashlib
import re
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mgp.jmpr import parse_jmpr_page  # noqa: E402

BASE = "https://apps.who.int/pesticide-residues-jmpr-database"
RAW = ROOT / "data_raw" / "sources" / "jmpr"
OUTPUT = ROOT / "data" / "jmpr_database.csv"
# Database spellings or combined entries that differ from the study key.
ALIASES = {
    "cartap hydrochloride": "CARTAP",
    "meptyldinocap": "MEPTYDINOCAP",
    "metalaxyl": "METALAXYL AND METALAXYL-M",
    "metalaxyl-m": "METALAXYL AND METALAXYL-M",
    "spinosad": "SPINOZAD",
    "spirotetramat": "SPIROTETRAMATE",
}


def _norm(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).casefold())


def _get(url: str, cache: Path) -> bytes:
    """Download once; later runs read the archived copy."""
    if not cache.exists():
        request = Request(url, headers={"User-Agent": "research-client/1.0"})
        with urlopen(request, timeout=60) as response:
            cache.write_bytes(response.read())
        time.sleep(1)
    return cache.read_bytes()


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    index = _get(f"{BASE}/Home/Range/All", RAW / "index.html").decode("utf-8", "replace")
    names = {_norm(unquote(name)): unquote(name) for name in re.findall(r'pesticide\?name=([^"]+)"', index)}
    ids = pd.read_csv(ROOT / "data" / "pesticide_ids.csv", dtype=str).fillna("")
    rows = []
    for record in ids.to_dict("records"):
        candidates = [ALIASES.get(record["pesticide_key"], ""), record["pesticide_key"], re.sub(r"\s*\(\d+\)\s*$", "", record.get("codex_name", ""))]
        name = next((names[_norm(item)] for item in candidates if _norm(item) in names), "")
        if not name:
            continue
        url = f"{BASE}/pesticide?name={quote(name)}"
        content = _get(url, RAW / f"{_norm(name)}.html")
        parsed = parse_jmpr_page(content.decode("utf-8", "replace"))
        accessed = date.fromtimestamp((RAW / f"{_norm(name)}.html").stat().st_mtime).isoformat()
        rows.append({
            "pesticide_key": record["pesticide_key"], "jmpr_name": name, "url": url,
            "accessed": accessed, "sha256": hashlib.sha256(content).hexdigest(), **parsed,
        })
    result = pd.DataFrame(rows).sort_values("pesticide_key")
    result["adi_year"] = result["adi_year"].astype("Int64")
    result.to_csv(OUTPUT, index=False, lineterminator="\n")
    print(f"Matched {len(result)} of {len(ids)} pesticides: {result.adi_type.value_counts().to_dict()}")


if __name__ == "__main__":
    main()
