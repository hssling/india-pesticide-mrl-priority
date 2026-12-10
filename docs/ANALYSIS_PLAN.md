# Study 25 Analysis Plan

**Version:** 1.0, frozen 10 December 2026 and registered as release v0.1.0.  
**Study:** Hazard, intake and MCDA prioritisation of registered pesticide–food uses without an Indian MRL.  
**Primary unit:** pesticide × crop pair. Pesticide-level summaries are secondary.  
**Author:** Siddalingaiah H S, ORCID 0000-0002-4771-8285.

## Objective and scope

The study prioritises registered Indian pesticide–food uses that have no pesticide-specific Indian MRL. It uses the
Study 24 v1.0.1 census as a fixed input and estimates dietary means from HCES 2023–24 at State/UT level. The primary
set contains 915 uncovered pairs, 226 pesticides and 72 crop keys. The analysis screens theoretical maximum intake
against acceptable daily intakes (ADIs), then uses hazard, dietary reach, regulatory network structure and MCDA to
organise possible regulatory actions.

The study does not measure residues or actual intake, estimate disease outcomes, or make a causal claim. HCES
microdata remain in `data_local`; only aggregated State/UT consumption enters the repository outputs. The complete
source addresses, access dates and SHA-256 hashes are in `data/source_register.csv` and the Study 24 manifest.

## What the designer saw before the freeze

Before the analysis freeze, the designer had seen the published Study 24 outputs, the HCES 2023–24 report's published
Statements 5R and 5U, and the per-pesticide counts of uncovered pairs. During the code review before the freeze
the designer also saw national survey-item consumption means, the Codex and EU benchmark values, counts of ADI sources
and of crops sharing survey baskets, and the largest contributors to the pilot. No full-data intake, ranking, network or
PCA results were computed before the freeze. The single permitted pre-freeze pilot is fluxapyroxad, selected because it
has 15 uncovered pairs among pesticides with a JMPR ADI and Codex limits; sulfur and gibberellic acid have more
uncovered pairs but no numeric ADI.

The fluxapyroxad pilot is disclosed here. At 60 kg body weight, its JMPR ADI is 0.02 mg/kg bw/day. National S0 TMDI
is 0.02056 mg/kg bw/day (102.78% ADI); national S1 TMDI is 0.02359 mg/kg bw/day (117.95% ADI). Rice at its FSSAI limit
of 5 mg/kg accounts for most of both. The pilot output also contains one record for each of the 36 States/UTs under
both scenarios. These are pilot values, not the study's full-data results. A first run of the pilot gave 65.87% (S0)
and 86.48% (S1); a code review then found errors in the summing and conversion rules, which were corrected before the
freeze (docs/DEVIATIONS.md).

## Fixed analysis inputs and rules

- **Uncovered set:** Study 24 rows with `category == registered_no_mrl`; exactly 915 pesticide–crop pairs, 226
  pesticides and 72 crops.
- **TMDI universe:** registered food pairs in `registered_with_mrl` or `registered_no_mrl` categories and
  `field_crop` or `stored_product` strata. `mrl_not_registered` pairs enter only sensitivity `X_unregistered`.
- **Consumption:** HCES 2023–24 survey-weighted per-capita means by State/UT, sector, State/UT × sector and All-India;
  section 5 recall period is 30 days and section 6 is 7 days. Crop quantities are converted to raw-commodity
  equivalents using the fixed crop-to-diet map (milled rice to paddy at 66%; flour to wheat at 90%; dry to fresh
  chilli by the JMPR drying factor of 10; oils to seed, and coconut oil through copra to coconut, at FAO India rates).
  Cereal and pulse group crops list the individual survey items, with the same factors.
- **Shared survey baskets:** where one survey item covers several crops and none has an item of its own (for example
  refined oil for cottonseed, safflower, soybean and sunflower), the item is divided equally among those crops (23 crops,
  171 uncovered pairs). Group entries and "cucurbits" are families of crops and may claim a whole item; the counting rule
  in P3 stops any item being counted twice. A basket used by only one study crop stays with that crop.
  Sensitivities `X_grouped_upper` (each crop gets the whole basket) and `X_grouped_zero` (these crops get nothing)
  bound the result. No-diet crops contribute zero in the primary analysis and are counted
  explicitly; State/UT estimates are not reduced to district estimates.
- **Body weight:** 60 kg primary, 55 kg sensitivity. Random seed: **20261210**.
- **Scenario IDs:** `S0_law` and `S1_codex_eu`.
- **S0 law today:** covered pairs use their FSSAI MRL; uncovered pairs use the applicable Study 24 legal default
  (0.01 mg/kg, or the applicable spice default).
- **S1 Codex/EU:** uncovered pairs use Codex commodity limits, then Codex group limits, then EU MRLs. EU MRLs marked
  `*` are at the limit of quantification (LOQ) and count as no benchmark. If no usable benchmark exists, the pair
  retains its S0 value and is labelled `none`.
- **Chilli:** consumption is counted as fresh fruit, so a Codex dried-chilli limit is not used. The fresh-pepper limit
  of the same pesticide is used instead (Peppers chili, then Peppers subgroup, then the fruiting-vegetable group unless
  it excludes chilli). Where only a dried limit exists, the pair falls through to EU.
- **Residue definitions:** record each benchmark definition and compare it with the FSSAI definition. Sensitivity
  `X_def_differs_drop` excludes pairs whose definitions differ materially. EU definitions are compared with FSSAI
  wording in the same way as Codex ones. Pesticides sharing a residue definition (Codex group ADIs, or one JMPR entry)
  are summed once.
- **ADI hierarchy:** latest JMPR value first, then EU. JMPR values come from the WHO JMPR database, with the Codex
  page as fallback and for group ADIs. The latest evaluation that states a position decides: where it set no ADI
  (data insufficient, ADI withdrawn, or "not necessary" only because no residue was expected), EU applies. A temporary ADI is retained and flagged. “ADI not specified”
  or “unnecessary” has no %ADI and is excluded from the over-100% list. When neither JMPR nor EU supplies an ADI, use
  TTC surrogates of 0.0003 mg/kg bw/day for IRAC groups 1A/1B (organophosphates and carbamates) and 0.0015 mg/kg
  bw/day otherwise. TTC rows remain identified separately from ADI-based results.

### Hazard tier rule

- **Tier 3:** any CLP Carc/Muta/Repr category 1A or 1B; IARC Group 1 or 2A; EPA “carcinogenic” or “likely” (or the
  older Group A or B); WHO class Ia or Ib; or an EU-identified endocrine disruptor.
- **Tier 2:** any CLP Carc or Repr category 2; IARC Group 2B; EPA “suggestive” (or the older Group C); WHO class II; CLP STOT RE
  (nervous-system effect); or an acetylcholinesterase inhibitor.
- **Tier 1:** assessed by at least one source, with none of the Tier 3 or Tier 2 flags.
- **Data-poor:** no entry in any hazard source. Report separately and use weight 2 in the primary network; sensitivity
  `D_datapoor_tier2` ranks these as Tier 2.

The latest published ECHA Annex VI ATP23 table is archived with its stated 1 February 2027 applicability date. The
EPA OPP annual cancer report located for this work covers evaluations available through July 2024. Source-specific
match statuses and evidence locators are retained in `data/pesticide_source_matches.csv`; unresolved or ambiguous
matches remain blank, not negative.

## P1. Hazard profile

For the 226 uncovered pesticides and their 915 pairs, report each hazard flag, tier, whether an ADI is available, ADI
source/type, and source coverage. Distinguish data-poor from assessed Tier 1. Report unmatched and ambiguous source
records as unresolved; do not convert them to negative classifications.

## P2. Dietary reach

For each uncovered pair, report State/UT and All-India mean per-capita consumption in g/day, expressed as raw
commodity equivalent. State reach is the count of States/UTs where the crop ranks in that State's top fifth of
mapped commodities by g/day attributable to the crop (after any basket split). Also report the number of States/UTs where each crop is among that top fifth. No-diet
crops have zero intake/reach in the primary analysis and are flagged; a separate sensitivity imputes consumption.

## P3. Intake screen

For pesticide or shared residue definition `p` and domain `d`:

`TMDI[p,d] = sum over survey food items i (limit × consumption[i,d] × factor / 1000) / body_weight_kg`.

Each survey item is counted at most once for a pesticide or shared definition. Where several registered crop pairs
cover the same item (a group crop and its member, or two members of one definition), the item takes the highest
limit × factor; a crop claims no more than its share of an item. The uncovered share is 1 − (TMDI from covered pairs
alone / TMDI from all pairs). A pair's own contribution (used for ranking and network weights) is limit × its crop's
consumption attributable to it.

Report TMDI in mg/kg bw/day, %ADI, uncovered share of S1 TMDI, and ADI type/source nationally and by State/UT under
both scenarios. Identify pesticides exceeding 100% ADI nationally or in any State/UT under S1, and list those with
no ADI separately. S1 no-benchmark pairs retain their S0 limits and remain identified as no benchmark. These
calculations are regulatory screening upper bounds by construction.

## P4. Network structure and closure

Build a bipartite graph of uncovered pesticide–crop pairs, weighted by hazard weight × S1 %ADI contribution. Primary
hazard weights are Tier 1 = 1, Tier 2 = 2, Tier 3 = 3 and data-poor = 2; sensitivity `W_hazard_139` uses 1/3/9.
Report pesticide and crop hubs by degree, strength and betweenness; identify weighted Leiden communities as candidate
regulatory bundles; and calculate greedy set cover for pesticide × Codex crop-group decisions. Report the number of
decisions required to close 50% and 80% of the weighted gap and an unweighted pair-count version.

## P5. State diet patterns

Construct the State/UT × commodity matrix for commodities with uncovered uses. Use survey-weighted per-capita means,
log-transform and standardise them, and include States/UTs with at least 1,000 sampled households. Retain components
using parallel analysis with 1,000 permutations, the 95th percentile and seed 20261210. Report component count,
loadings, a biplot and State clustering on component scores; compare the patterns with State S1 intake from uncovered
uses. If PCA has a single dominant component or adds no useful pattern, move it to the supplement or drop it with a
recorded deviation.

## P6. Multi-criteria priority

Rank uncovered pairs with TOPSIS as primary and pesticide-level ranking as secondary. Primary criteria are hazard tier,
S1 %ADI contribution, State reach and registration breadth (number of registered products carrying the claim).
Equal weights are primary. If criteria correlate at |rho| > 0.8, keep the criterion listed first. Apply log10(1+x) to
skewed criteria before vector normalisation. Compare TOPSIS with VIKOR and simple additive weighting (SAW), report
Kendall's tau, and provide entropy-weight and rank-normalisation sensitivities.

SMAA uses 10,000 Dirichlet(1,…,1) weight draws, seed 20261210, and reports each pair's probability of ranking in the
top 20 and mean rank. The action matrix crosses health priority with ease of action: a Codex or usable EU benchmark
exists versus no benchmark. “Quick wins” are high priority with an adoptable benchmark. The `X_p90` sensitivity uses
State consumer P90 per-capita values by commodity (published only where at least 10 households consumed the item;
the mean is used otherwise); it is not a total-diet percentile.

## P7. Causal diagram

Maintain the dagitty DAG from registration through label use, residue on crop, processing and dietary intake to
health outcome, including off-label use, use intensity, other routes, diet pattern, age, tobacco, SES and registry
coverage. Mark dietary intake as theoretical and estimated in this study. State the minimal back-door adjustment set
for a future ecological analysis. The DAG guides future work only; this study makes no causal estimate.

## Sensitivity analyses

| ID | Change |
|---|---|
| `X_bw55` | Body weight 55 kg |
| `X_adi_eu_first` | EU ADI before JMPR |
| `X_fill_maxfssai` | Fill S1 no-benchmark pairs with the pesticide's highest FSSAI MRL on any crop |
| `X_crop_specific` | Study 24 crop-specific coverage variant |
| `X_unregistered` | Add `mrl_not_registered` pairs |
| `X_def_differs_drop` | Drop materially different residue definitions |
| `X_nodiet_impute` | Impute no-diet crops using median consumption in their Codex group |
| `X_grouped_upper` | Give each crop the whole of a shared HCES basket |
| `X_grouped_zero` | Give crops sharing a basket nothing from it |
| `X_rice_milled` | Rice limits applied to milled rice, without conversion to paddy |
| `X_p90` | Use State commodity consumer P90 values |
| `W_entropy` | Entropy weights |
| `W_rank_norm` | Rank normalisation |
| `W_hazard_139` | Hazard weights 1/3/9 |
| `D_datapoor_tier2` | Rank data-poor pesticides as Tier 2 |

## Planned displays and order

1. **Table 1:** hazard profile and intake-screen summary (P1, P3), including tiers, ADI availability and S1 values above
   100% ADI.
2. **Table 2:** top 20 priority pairs with TOPSIS score, SMAA top-20 probability, tier, S1 %ADI contribution, reach and
   benchmark availability.
3. **Figure 1:** uncovered-pair bipartite network with hubs, communities and set-cover curve.
4. **Figure 2:** State/UT map of S1 %ADI from uncovered uses with PCA diet clusters.
5. **Figure 3:** action matrix, labelled quick wins.
6. **Supplement:** DAG, PCA biplot/loadings, complete rankings and SMAA acceptability, VIKOR/SAW comparison, all
   sensitivities, mapping tables, hazard source table and deviations/reliability.

Execution order after the freeze: Tasks 11–12 compute P1–P6 and sensitivities; Task 13 prepares display items; Task 14
is the single author hold, checking every crop-to-HCES map and a seeded 10% sample of pesticide-source matches
(capped at 150 rows); Task 15 drafts the manuscript; Task 16 performs final review and release preparation.

## Wording rule

TMDI is always labelled **“theoretical maximum (screening) intake”**. The words **“exposure”** and **“risk”** are
never used for TMDI in text, tables or figures. Do not imply that a food is unsafe or that theoretical intake is
measured intake.

## Freeze and publication

This plan was frozen as v1.0 on 10 December 2026, before any full-data %ADI, ranking, network or PCA result was
computed; the only intake calculation on real data was the disclosed fluxapyroxad pilot. Later changes are recorded in
`docs/DEVIATIONS.md` with the date and whether results had been seen.
