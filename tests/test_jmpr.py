import pandas as pd


def _page(*rows):
    body = "".join(
        f"<tr><td>{year}\n</td><td style='text-align: right;'>{adi}\n</td><td></td>"
        f"<td>{comment}</td><td><a href='./Document/1'>Report.pdf</a></td></tr>"
        for year, adi, comment in rows
    )
    return (
        "<table id='generalInformation'><tr><td>CAS number:</td><td>1-2-3</td></tr></table>"
        "<table id=\"evaluations\" class='JMPRtable'><tr><th>Year</th><th>ADI</th></tr>"
        f"{body}</table>"
    )


def test_latest_stated_adi_wins_and_empty_years_are_skipped():
    from mgp.jmpr import parse_jmpr_page

    result = parse_jmpr_page(_page(("2019", "", ""), ("2004", "0-0.02 (1999)", ""), ("1990", "0-0.5", "")))

    assert (result["adi_mg_kg_bw"], result["adi_type"], result["adi_year"]) == (0.02, "numeric", 2004)


def test_latest_insufficient_data_means_no_adi():
    from mgp.jmpr import parse_jmpr_page

    comment = "The available toxicological database was insufficient as a basis to establish HBGVs"
    result = parse_jmpr_page(_page(("2024", "", comment), ("2004", "0-0.01", "")))

    assert result["adi_mg_kg_bw"] is None
    assert (result["adi_type"], result["adi_year"]) == ("not_established", 2024)


def test_adi_not_specified_and_temporary():
    from mgp.jmpr import parse_jmpr_page

    assert parse_jmpr_page(_page(("2010", "Not specified", "")))["adi_type"] == "not_specified"
    assert parse_jmpr_page(_page(("2010", "", "ADI unnecessary")))["adi_type"] == "not_specified"
    temporary = parse_jmpr_page(_page(("1995", "0-0.003", "Temporary ADI")))
    assert (temporary["adi_mg_kg_bw"], temporary["adi_type"]) == (0.003, "temporary")


def test_database_overrides_codex_but_keeps_group_definitions():
    from mgp.jmpr import apply_jmpr_database

    columns = ["residue_def_key", "pesticide_keys", "adi_mg_kg_bw", "adi_type",
               "adi_source", "adi_year", "residue_definition_text"]
    codex = pd.DataFrame([
        ["a", "a", 0.1, "numeric", "jmpr", 2000, "a"],
        ["b", "b", 0.1, "numeric", "jmpr", 2000, "b"],
        ["ebdc", "mancozeb", 0.03, "group", "jmpr", 1993, "ebdc"],
    ], columns=columns)
    database = [
        {"pesticide_key": "a", "adi_mg_kg_bw": "0.05", "adi_type": "numeric", "adi_year": "2020"},
        {"pesticide_key": "b", "adi_mg_kg_bw": "", "adi_type": "not_established", "adi_year": "2024"},
        {"pesticide_key": "c", "adi_mg_kg_bw": "0.2", "adi_type": "numeric", "adi_year": "2011"},
        {"pesticide_key": "mancozeb", "adi_mg_kg_bw": "0.05", "adi_type": "numeric", "adi_year": "1993"},
    ]

    result = apply_jmpr_database(codex, database).set_index("pesticide_keys")

    assert result.loc["a", "adi_mg_kg_bw"] == 0.05
    assert "b" not in result.index  # falls through to EU or the TTC surrogate
    assert result.loc["c", "adi_mg_kg_bw"] == 0.2
    assert result.loc["mancozeb", "adi_type"] == "group"
    assert result.loc["mancozeb", "adi_mg_kg_bw"] == 0.03


def test_not_necessary_because_no_residue_is_not_a_low_concern_finding():
    from mgp.jmpr import parse_jmpr_page

    result = parse_jmpr_page(_page(("1966", "ADI NOT NECESSARY", "ON BASIS OF NO RESIDUE IN FOOD")))

    assert result["adi_type"] == "not_established"


def test_compounds_sharing_one_jmpr_entry_share_one_definition():
    from mgp.jmpr import apply_jmpr_database

    columns = ["residue_def_key", "pesticide_keys", "adi_mg_kg_bw", "adi_type",
               "adi_source", "adi_year", "residue_definition_text"]
    shared = {"jmpr_name": "METALAXYL AND METALAXYL-M", "adi_mg_kg_bw": "0.08",
              "adi_type": "numeric", "adi_year": "2002"}
    database = [{"pesticide_key": "metalaxyl", **shared}, {"pesticide_key": "metalaxyl-m", **shared}]

    result = apply_jmpr_database(pd.DataFrame(columns=columns), database)

    assert result["residue_def_key"].tolist() == ["metalaxyl and metalaxyl m"] * 2
    assert result["adi_type"].tolist() == ["group", "group"]
    assert result["residue_definition_text"].nunique() == 1
