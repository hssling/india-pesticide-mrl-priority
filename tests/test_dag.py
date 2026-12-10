import networkx as nx


def test_dag_acyclic():
    from mgp.dag import DAG

    assert nx.is_directed_acyclic_graph(DAG)
    assert set(DAG) == {
        "registration", "label_use", "off_label_use", "use_intensity", "residue_on_crop",
        "processing", "dietary_intake", "other_routes", "diet_pattern", "age", "tobacco",
        "ses", "registry_coverage", "health_outcome", "recorded_outcome",
    }
    assert nx.has_path(DAG, "registration", "dietary_intake")
    assert DAG.nodes["dietary_intake"]["estimated"] is True


def test_dag_adjustment():
    from mgp.dag import DAG, adjustment_set

    exposure, outcome = "dietary_intake", "health_outcome"
    adjustment = adjustment_set(exposure, outcome)

    assert {"age", "tobacco"} <= adjustment
    assert "processing" not in adjustment
    backdoor = DAG.copy()
    backdoor.remove_edges_from(list(backdoor.out_edges(exposure)))
    assert nx.is_d_separator(backdoor, {exposure}, {outcome}, adjustment)
    for node in adjustment:
        assert not nx.is_d_separator(backdoor, {exposure}, {outcome}, adjustment - {node})
