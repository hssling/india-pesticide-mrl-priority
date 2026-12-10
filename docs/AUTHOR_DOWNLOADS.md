# Author downloads (study 25)

All hazard source files currently required by the pipeline are archived. EPA's latest located OPP annual cancer report is the 2024 report, covering evaluations available through July 2024; the EPA-authored copy is hosted by the National Pesticide Information Center. The report is therefore a dated source, not a claim of EPA evaluations through 2026.

The ECHA Annex VI workbook, ECHA ED export, and IARC official CSV are archived in `data_raw/sources/`. The two EPA PDFs in the author's Downloads folder (`cancer_guidelines_final_3-25-05.pdf` and `2023 CARC WoE Guidance.pdf`) are general EPA method/guidance documents; they do not replace the pesticide-by-pesticide OPP carcinogenicity evaluation list. The archived 2024 annual report is in `data_raw/sources/epa_carc.pdf`.

The EU MRL export was obtained from the Commission's public DataLake API on 10 Dec 2026 as
`data_raw/sources/eu_mrls.jsonl`; its URL and SHA-256 are recorded in `data/source_register.csv`. The author download
fallback no longer applies to this source.

The EU active substances export, including CAS, ADI and approval status, was obtained from the Commission's public
DataLake API on 10 Dec 2026 as `data_raw/sources/eu_active_substances.jsonl`; its URL and SHA-256 are recorded in
`data/source_register.csv`.

No hazard-source fallback was needed after archiving the 2024 EPA OPP report.

The official IRAC Mode of Action Classification Scheme v11.5 (February 2026) is archived as `data_raw/sources/irac_moa.pdf`. The source register gives its URL and SHA-256. The Task 5 runner reads groups 1A and 1B on PDF page 8 for the acetylcholinesterase-inhibition flag and the organophosphate and carbamate TTC. [Official IRAC classification PDF](https://irac-online.org/documents/moa-classification./?ext=pdf)

`data/pesticide_source_matches.csv` records each pesticide's CAS evidence and source-specific match status, selected record, and candidate details. The runner resolves CAS using exact ISO-name evidence from the EU, ECHA Annex VI, IARC, and WHO tables. It matches those sources by exact CAS first and uses a unique exact name if no supplied CAS conflicts. Study 24 parent keys can represent an MRL group across salts, esters, or isomers. Those MRL relationships alone do not establish chemical identity for hazard assessment.

EU API rows for the same substance ID can repeat the assessment while linking different MRL residue rows. The runner uses the shared ADI and approval status when the substance records agree, retains all links in the audit, and reports the active-substance name on the ADI row. If different EU substances share a CAS, a single matching ISO name can establish which record applies.

The runner reads the ECHA Annex VI ATP23 sheet, IARC CSV, the WHO classification tables and CAS index, the ECHA ED assessment export, and EPA's cancer tables on PDF pages 13–29. The audit retains ATP applicability dates and the source page or row for review. EPA classifications require exact CAS. Where one exact CAS has a single evaluative descriptor and other rows only cross-reference it or provide no assessment, the runner retains those rows in the audit and uses the evaluative descriptor. EPA listings without a usable descriptor, pending or inconclusive ECHA ED entries, and WHO obsolete or fumigant entries without a hazard class appear in the audit with blank assessment flags. EU approval is context. Unmatched and ambiguous records leave the corresponding hazard fields blank.

The ADI table applies the JMPR, EU, then TTC hierarchy. Explicit JMPR non-specification is retained. For the Codex dithiocarbamates entry, the published group ADI applies to the EBDCs listed on that page. Other pesticides mapped to the same group MRL follow the remaining ADI hierarchy. The February 2026 IRAC list directly establishes group 1A and 1B membership for matched pesticides. The protocol assigns the general TTC to other pesticides without a JMPR or EU ADI.
