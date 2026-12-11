# Which missing pesticide residue limits matter most for Indian diets? Hazard, intake and multi-criteria prioritisation of uncovered registered uses

Code and derived outputs for a study by Siddalingaiah H S.

**Status:** release v1.0.0 holds the full results. They follow Analysis Plan v1.0, registered as v0.1.0 before any full-data result was produced; departures are listed in `docs/DEVIATIONS.md`. The intake figures are screening values (every treated food assumed to carry the limit), not exposure or risk estimates.

DOI: [10.5281/zenodo.25086158](https://doi.org/10.5281/zenodo.25086158) (v1.0.0, full results); [10.5281/zenodo.25066271](https://doi.org/10.5281/zenodo.25066271) (v0.1.0, analysis plan); all versions: [10.5281/zenodo.25066270](https://doi.org/10.5281/zenodo.25066270).

Cached Codex pesticide pages are not redistributed: their addresses and SHA-256 hashes are in
`data/study24/data/codex_pages.csv`.

## Data

Study 24 census (Zenodo 10.5281/zenodo.25044776); HCES 2023-24 unit-level data (MoSPI, registered access; only aggregates are released); JMPR/Codex, EU, ECHA, IARC, US EPA and WHO hazard and ADI publications. Unit-level survey files are not redistributed; obtain them from the original provider.
Only code and aggregate outputs are kept here.

## Layout

| Folder | Content |
|---|---|
| `docs/` | Analysis plan and data notes |
| `src/` | Analysis code |
| `outputs/` | Aggregate results tables (no unit-level data) |
| `tests/` | Checks of the data build and of the results |

## Licence

Code: MIT (`LICENSE`). Derived aggregate outputs: CC BY 4.0 (`LICENSE-DATA`).

## Citation

See `CITATION.cff`.
