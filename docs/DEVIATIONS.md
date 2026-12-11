# Deviations and source limitations

This log accompanies Analysis Plan v1.0. It records implementation rulings and source coverage limits that affect
interpretation. No full-data intake, ranking, network or PCA results have been computed before the Task 10 freeze;
the fluxapyroxad pilot is the only permitted real-data intake calculation at this stage.

| Date | Item | Decision and interpretation |
|---|---|---|
| 10 Dec 2026 | ECHA Annex VI | Use the latest published ATP23 workbook and retain its applicability date (1 Feb 2027). It is prospective at the study's data cutoff; it must not be described as already applicable. |
| 10 Dec 2026 | EPA carcinogenicity source | Use the EPA-authored OPP Annual Cancer Report 2024, available through July 2024, hosted by NPIC. This is the latest report located for the source collection. It does not establish that EPA has published no later evaluations. |
| 10 Dec 2026 | Hazard identity links | Accept exact CAS links or unique exact-name matches only where the supplied CAS does not conflict. Keep ambiguous and unmatched records blank and report them in the source audit. |
| 10 Dec 2026 | EU ADI records | Repeated records for one EU substance can link to multiple residue rows. Preserve all links in the audit and use a shared assessment only when the substance records agree. Conflicting identities remain unresolved. |
| 10 Dec 2026 | Group ADI scope | Apply the Codex dithiocarbamate group ADI only to the members named by that Codex page (mancozeb, maneb, metiram and zineb); shared group MRL mapping alone does not establish group-ADI membership. |
| 10 Dec 2026 | Pre-freeze pilot | Compute fluxapyroxad only, as specified. Its 18 registered food pairs include 15 uncovered pairs; no other pesticide intake result is produced before freeze. |

## Corrections after code review, before the freeze (10 Dec 2026)

These are changes made to the code before registration, after the first pilot values had been seen. None was chosen
for its effect on results; each brings the code into line with a stated rule.

| Item | What was wrong | Correction |
|---|---|---|
| Group and member crops | A group pair and a member-crop pair both counted the same food | Each survey item counted once per pesticide, at the highest limit × factor |
| Shared definitions | Members of one definition were added together | Counted once per definition |
| Chilli limits | Codex dried-chilli limits (about 10 × fresh) were applied to green chillies | Fresh-pepper limits used; dried-only falls through to EU |
| Dry chillies | Left out of chilli consumption | Added as fresh equivalent (factor 10) |
| Rice | Milled rice was not converted, although wheat flour was | Converted to paddy (66%); `X_rice_milled` added |
| Rice, wheat, chickpea items | Chira, muri, maida, suji, besan and similar items missing | Added |
| Coconut oil | Converted only to copra | Converted through copra to coconut |
| EPA letter groups | "Group B" and "Group C" carcinogens scored as no flag | B with "likely" (tier 3), C with "suggestive" (tier 2) |
| JMPR ADIs | Read only from Codex pages | Read from the WHO JMPR database, as the specification requires |
| EU residue definitions | Not recorded or compared | Recorded and compared with FSSAI wording |
| Pilot count | No-diet crops counted instead of pairs | Pairs counted |
| Shared survey baskets | Each of several crops took the whole basket | Divided equally among them; `X_grouped_upper` and `X_grouped_zero` bound it. This changes the approved design (section 5.3); approved by the author |
| 90th percentile | Published for cells with very few consuming households | Withheld where fewer than 10 households consumed the item |
| Codex pages | Cached pages were committed to the repository | Not redistributed; addresses and hashes are kept |

## Choices fixed at implementation, after the freeze

The plan did not specify these. Each was fixed in code before the results it affects were seen; P1-P3 results had been
seen when the P4-P6 choices were fixed.

| Date | Choice |
|---|---|
| 11 Dec 2026 | X_crop_specific: pairs that lose group coverage take the legal default in S1 too, as no Codex lookup was made for them |
| 11 Dec 2026 | X_unregistered: benomyl, maneb and nabam join their shared definitions; copper rows with no numeric limit are left out |
| 11 Dec 2026 | X_adi_eu_first: the lowest member EU ADI is used within a shared definition |
| 11 Dec 2026 | State reach: the top-fifth bar is set by single crops; group entries are counted against it |
| 11 Dec 2026 | A criterion is "skewed", and log-transformed, when its skewness exceeds 1 |
| 11 Dec 2026 | Action matrix: high priority is the top fifth of TOPSIS scores |
| 11 Dec 2026 | PCA columns are crops; crops measured by the same survey items form one column. States are clustered by Ward's method on the retained scores, with 2-6 clusters chosen by silhouette width |
| 11 Dec 2026 | Registration breadth is the number of distinct registered products per pair, mapped with Study 24's name maps and corrections |
| 11 Dec 2026 | Correction, made after P3-P6 results had been seen: Study 24's crop map holds no Codex crop group (the column is empty), so set-cover decisions were single pairs and `X_nodiet_impute` changed nothing. Groups are now taken from the Codex Classification of Foods and Animal Feeds (CXA 4, 1993 text; `data/codex_crop_groups.csv`). Pair-count decisions for 50%/80% closure changed from 458/732 to 252/526, and hazard-weighted from 5/43 to 5/39; primary P3 values and the P6 ranking did not change |
| 11 Dec 2026 | After results had been seen: the action-matrix group the plan calls quick wins is labelled "limit to assess", because adopting the Codex rice limits behind several of them would put the screening intake above the ADI. A rank correlation between State rice quantity and the State count is reported as description; it was not in the plan |

## Pilot sanity checks

`outputs/pilot_fluxapyroxad.csv` contains 74 rows: 37 domains (All-India plus 36 States/UTs) under each of
`S0_law` and `S1_codex_eu`. All TMDI values are finite and nonnegative and use mg/kg bw/day; %ADI uses the JMPR ADI
of 0.02 mg/kg bw/day. National TMDI is 0.020556 under S0 and 0.023589 under S1 (first run: 0.013173 and 0.017296). S1 exceeds S0 because the Codex
benchmarks on some uncovered pairs are higher than the legal default. No pilot crop was marked `no_diet_data`.

## Verification environment

The complete suite passes with `C:\Python314\python.exe -m pytest -q`. Python 3.14's scikit-learn 1.7.2 is installed
in its user site; Python's `-I` isolated mode hides that user site. Use the non-isolated test command for the complete
suite. The numbered data runners may still use isolated mode when their dependencies are available to the interpreter.

## Corrections after independent review (11 December 2026, after results had been seen)

Two checks by AI review agents (code; manuscript) found errors. Every change below was made after the first results had been
seen. Before and after values are national screening results with an ADI; the earlier values are in git history.

| Date | Item | Change and effect |
|---|---|---|
| 11 Dec 2026 | Rice commodity basis | The Codex limit for paddy ("Rice") had been applied to milled rice converted back to paddy, although Codex sets limits for polished and husked rice. S1 now takes the polished limit, else the husked limit, applied to the weight of milled rice (0.66 of paddy); husked limits on polished rice overstate residues. Nine benchmark rows changed. The registered approach is kept as sensitivity `X_rice_paddy`. |
| 11 Dec 2026 | Coarse grains | 35% of households with coarse-grain consumption recorded only the total (items 001, 002). The unrecorded part is now shared over the named grains within each domain. |
| 11 Dec 2026 | Source identity | Name matching had discarded entries when no single CAS number could be resolved. Two independent hand builds of source record names (`data/hazard_name_matches*.csv`; the first was written after reading the second builder's summary of doubtful cases) now override it. 29 tiers changed; data-poor pesticides fell from 49 to 24. |
| 11 Dec 2026 | Copper salts | The four salts now form one definition with the EU ADI for copper compounds (0.07 mg/kg bw/day), replacing the surrogate threshold. |
| 11 Dec 2026 | Sulfur, lime sulfur | Approved in the EU with no ADI considered necessary: treated as "not specified" (the threshold of toxicological concern does not cover inorganics). |
| 11 Dec 2026 | Iprobenfos | An organophosphate outside the IRAC list: given the cholinesterase flag (tier 2) and the 0.0003 mg/kg bw/day surrogate. |
| 11 Dec 2026 | Dithiocarbamates | Limits are expressed as CS2 and ADIs as the parent compound. Intake is now multiplied by molecular weight per unit / (CS2 units x 76.14): ziram 2.01, thiram 1.58, propineb 1.90, mancozeb group 1.78. |
| 11 Dec 2026 | Shared definitions in `X_unregistered` | Methamidophos (acephate) and ferbam (ziram) had been dropped silently; both now join their definition. |
| 11 Dec 2026 | Set cover | Added a weighting that does not depend on the size of a foreign limit (hazard weight x consumption), at the reviewer's request. Post hoc. |
| 11 Dec 2026 | Author check | The crop sheet showed whole survey baskets, not each crop's share (19 rows marked N for this reason only). The author confirmed the mappings and factors; the display is fixed. 23 of 23 sampled pesticide matches were confirmed before the matching correction; rows that changed went back to the author. |
| 11 Dec 2026 | Headline effect | Above the ADI with Codex or EU limits adopted: 10 before, 7 after (current law: 5 before, 5 after). Decisions covering half the hazard-weighted gap: 5 before, 13 after. |

## Author check and the corrections it led to (11 December 2026, after results had been seen)

| Date | Item | Change and effect |
|---|---|---|
| 11 Dec 2026 | Author check | Crop-to-survey matches (72), sampled pesticide-to-source matches (23) and the limits behind the top 20 uses (20) were checked; counts are in `data/author_check_summary.csv`. All crop mappings and source limits were confirmed. Two faults were in the check sheets only: whole survey baskets shown for shared items, and published rice limits under a heading that said the screen used them. |
| 11 Dec 2026 | Free acid and ester | A WHO class listed for a free acid was applied to the registered ester in five cases. Removed (`data/author_corrections.csv`). The author raised fluthiacet-methyl; the same rule was applied to the other four. Pyrazosulfuron-ethyl, whose only hazard entry this was, moved from tier 1 to data-poor; no other tier changed. |
| 11 Dec 2026 | Related-form entries | EPA entries for cyfluthrin (a combined review with beta-cyfluthrin) and copper compounds are now labelled as such; they carry no hazard flag. Triflumizole takes CAS 68694-11-1 (99387-89-0 is the former number). |

In `outputs/p6_topsis.csv` and `outputs/p6_datapoor.csv` the column `limit` is the value applied to paddy-equivalent weight, so a Codex polished or husked rice limit appears multiplied by 0.66; the published values are in `data/benchmarks.csv` (`s1_limit`).

## Analyses added after a pre-submission review (11 December 2026, after results had been seen)

A blind review by an AI agent asked for these; each was checked against the primary source before it was added. None
replaces a registered analysis.

- **80% of the ADI and body weight 50 kg.** FSSAI's final guidance on fixing maximum residue limits (March 2022) uses
  60 kg and says screening intake should not exceed 80% of the ADI, so counts at 80% are now reported. The 2021 draft
  of that guidance used 50 kg; it is superseded and 50 kg is run only as a sensitivity analysis (`X_bw50`).
- **Dried-chilli factor 7** (`X_chilli7`). The 2007 JMPR meeting recommends 7 where residues are measured on fresh
  chilli and 10 where they come from sweet peppers. The registered factor of 10, which the 2022 FSSAI guidance also
  gives for fresh peppers, is kept as the primary.
- **Ranking without surrogate-threshold uses** (`X_no_surrogate`), because later guidance does not use a threshold of
  toxicological concern where toxicity data are legally required.
- Figures redrawn to the target journal's artwork rules; no data changed.

