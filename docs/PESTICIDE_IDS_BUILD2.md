# Task 5 independent pesticide ID build

The partial build in `data/pesticide_ids_build2.csv` contains the 226 uncovered pesticide keys from the Study 24 v1.0.1 file `data/study24/data/codex_pesticides.csv`. Each `codex_name` is copied as recorded for its exact `pesticide_key`. The pinned input supplies 119 names and leaves 107 blank.

All 226 rows have blank `cas`, `eu_name`, and `echa_name` fields. CAS-first and exact ISO name matching await the EU active-substance export (`eu_active_substances.xlsx`), ECHA Annex VI (`echa_annex_vi.xlsx`), and IARC list of classifications (`iarc_list.xlsx`). The source register lists these files as `author_download`.

The other four missing downloads in the source register are `eu_mrls.xlsx`, `echa_ed_list.xlsx`, `who_hazard_2019.pdf`, and `epa_carc.pdf`. [Author download instructions](AUTHOR_DOWNLOADS.md)
