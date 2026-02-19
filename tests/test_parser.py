from app.parser import parse_message


def test_parse_full_line_definition() -> None:
    text = (
        "Cutting 2 min -> Welding 4 min with 2 operators -> "
        "Painting 3 min with 1 operator. "
        "Parts arrive every 1.5 min. Simulate for 8 hours with 20 runs."
    )

    result = parse_message(text)

    assert len(result.station_patches) == 3
    names = [s.name for s in result.station_patches]
    assert names == ["Cutting", "Welding", "Painting"]
    assert result.station_patches[1].servers == 2
    assert result.interarrival_min == 1.5
    assert result.horizon_min == 480
    assert result.replications == 20


def test_parse_rate_style_arrival() -> None:
    result = parse_message("Assembly 2 min. 30 parts per hour. 10 hour shift")
    assert result.interarrival_min == 2.0
    assert result.horizon_min == 600


def test_parse_numbered_stage_blocks_with_cycle_parallel_and_rework() -> None:
    text = (
        "our process stages include 1. machinng ( cycle time = 12, prallel machine=0, throughput = 10, "
        "wip=16, rework rate = 4%) 2. heated treatment ( cycle time = 45 prallel machine=0, throughput = 1.33 "
        "wip=30, rework rate = 1%) 3. surface finishing ( cycle time = 8 prallel machine=0, throughput = 15 "
        "wip=10, rework rate = 3%) 4.inspection ( cycle time = 10, prallel machine=0, throughput = 6 wip=22, "
        "rework rate = 6%) 5.packing and shipping ( cycle time = 6 prallel machine=0, throughput = 10, "
        "wip=12, rework rate = 0.5%) ."
    )

    result = parse_message(text)

    assert len(result.station_patches) == 5
    names = [s.name for s in result.station_patches]
    assert names == [
        "Machinng",
        "Heated Treatment",
        "Surface Finishing",
        "Inspection",
        "Packing & Shipping",
    ]

    assert result.station_patches[0].process_time_min == 12
    assert result.station_patches[0].servers == 1
    assert result.station_patches[0].defect_rate == 0.04
    assert result.station_patches[4].defect_rate == 0.005


def test_parse_time_only_sentences_attach_to_previous_step_and_ignore_config_step_noise() -> None:
    text = (
        "We assemble mobile chargers in small production. "
        "PCB insertion. It takes about 2 minutes with 1 machine. "
        "Soldering and wiring. This takes around 4 minutes with 1 machine. "
        "Testing takes 3 minutes with 1 machine. "
        "Packaging takes 1.5 minutes with 1 machine. "
        "If testing fails, it goes back to soldering. "
        "We run the line for 8 hours."
    )

    result = parse_message(text)

    assert [s.name for s in result.station_patches] == [
        "PCB Insertion",
        "Soldering & Wiring",
        "Testing",
        "Packaging",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]
    assert [s.servers for s in result.station_patches] == [1, 1, 1, 1]

    bad_names = {s.name for s in result.station_patches}
    assert "It About" not in bad_names
    assert "This Around" not in bad_names
    assert "We Run" not in bad_names

    assert result.rework_links and result.rework_links[0].from_step == "Testing"
    assert result.rework_links[0].to_step == "Soldering & Wiring"
    assert result.horizon_min == 480.0
    assert result.interarrival_min is None


def test_parse_resource_and_connector_sentences_attach_and_do_not_create_steps() -> None:
    text = (
        "With 2 operators. "
        "PCB insertion takes 2 minutes. "
        "Then. "
        "Soldering and wiring takes 4 minutes. "
        "It uses 3 machines. "
        "After that. "
        "Testing takes 3 minutes. "
        "Finally. "
        "Packaging takes 1.5 minutes."
    )

    result = parse_message(text)

    assert [s.name for s in result.station_patches] == [
        "PCB Insertion",
        "Soldering & Wiring",
        "Testing",
        "Packaging",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]
    assert [s.servers for s in result.station_patches] == [2, 3, None, None]

    bad_names = {s.name for s in result.station_patches}
    assert "With Operators" not in bad_names
    assert "Then" not in bad_names
    assert "After That" not in bad_names
    assert "Finally" not in bad_names


def test_parse_rule_and_config_sentences_do_not_create_fake_steps() -> None:
    text = (
        "Rinsing takes 2 minutes. "
        "Filling takes 3 minutes. "
        "There are two machines working in parallel. "
        "After rinsing then go to filling. "
        "Inspection takes 1 minute. "
        "Sometimes bottles fail inspection and go back to filling. "
        "We run 8 hours a day."
    )

    result = parse_message(text)

    assert [s.name for s in result.station_patches] == [
        "Rinsing",
        "Filling",
        "Inspection",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 3.0, 1.0]
    assert [s.servers for s in result.station_patches] == [None, 2, None]
    assert result.horizon_min == 480.0

    assert result.rework_links and result.rework_links[0].from_step == "Inspection"
    assert result.rework_links[0].to_step == "Filling"

    bad_names = {s.name for s in result.station_patches}
    assert "There Are Two Machines Working In Parallel" not in bad_names
    assert "After Rinsing" not in bad_names
    assert "Go To Filling" not in bad_names
    assert "Sometimes Bottles Fail Inspection And Go Back To Filling" not in bad_names


def test_parse_connector_phrase_station_name_is_cleaned_to_operation_name() -> None:
    text = (
        "PCB insertion takes 2 minutes. "
        "Soldering and wiring takes 4 minutes. "
        "Testing takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]
    assert names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]
    assert "Finally Good Units Go To Packaging Which" not in names


def test_parse_mobile_charger_text_with_coreference_and_action_sentences() -> None:
    text = (
        "We assemble mobile chargers in small production. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "Sometimes units fail testing and go back to soldering."
    )

    result = parse_message(text)

    assert [s.name for s in result.station_patches] == [
        "PCB Insertion",
        "Soldering & Wiring",
        "Testing",
        "Packaging",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]
    assert [s.servers for s in result.station_patches] == [None, None, None, None]

    assert result.rework_links and result.rework_links[0].from_step == "Testing"
    assert result.rework_links[0].to_step == "Soldering & Wiring"


def test_parse_mobile_charger_with_receiving_preface_does_not_keep_receiving_without_time() -> None:
    text = (
        "First we receive components. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "Sometimes units fail testing and go back to soldering."
    )

    result = parse_message(text)
    assert [s.name for s in result.station_patches] == [
        "PCB Insertion",
        "Soldering & Wiring",
        "Testing",
        "Packaging",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]


def test_parse_standalone_arrival_reply_is_not_treated_as_step() -> None:
    result = parse_message("every 1 minute")

    assert result.interarrival_min == 1.0
    assert result.station_patches == []


def test_parse_mobile_charger_paragraph_expected_steps_and_rework() -> None:
    text = (
        "We assemble mobile chargers in small production. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "Sometimes units fail testing and go back to soldering."
    )

    result = parse_message(text)

    assert [s.name for s in result.station_patches] == [
        "PCB Insertion",
        "Soldering & Wiring",
        "Testing",
        "Packaging",
    ]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]
    assert result.rework_links and result.rework_links[0].from_step == "Testing"
    assert "soldering" in result.rework_links[0].to_step.lower()


def test_rework_target_creates_missing_step_when_not_present_in_actions() -> None:
    text = (
        "PCB insertion takes 2 minutes. "
        "Testing takes 3 minutes. "
        "Sometimes units fail testing and go back to soldering."
    )

    result = parse_message(text)

    names = [s.name for s in result.station_patches]
    assert "Testing" in names
    assert any("soldering" in n.lower() for n in names)
    assert result.rework_links and result.rework_links[0].from_step == "Testing"


def test_parse_charger_with_if_they_fail_creates_no_decision_station() -> None:
    text = (
        "We assemble mobile chargers in small production. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "If they fail, they go back to soldering. "
        "Finally, good units go to packaging, which takes 1.5 minutes."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]

    assert names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]
    assert [s.process_time_min for s in result.station_patches] == [2.0, 4.0, 3.0, 1.5]
    assert "If They Fail" not in names
    assert result.rework_links and result.rework_links[0].from_step == "Testing"
    assert result.rework_links[0].to_step == "Soldering & Wiring"
    assert result.process_graph is not None
    graph_edges = [(e.from_step, e.to_step, e.edge_type) for e in result.process_graph.edges]
    assert ("Testing", "Soldering & Wiring", "rework_fail") in graph_edges


def test_parse_biscuit_packing_line_with_parallel_resource_and_clean_names() -> None:
    text = (
        "In biscuit packing, trays go to counting. "
        "It takes 1.2 minutes. "
        "We have 2 counting machines working in parallel. "
        "Then units go to sealing, which takes 3 minutes. "
        "Next, go to labeling. It takes 0.8 minutes. "
        "Finally go to carton packing, which takes 1.0 minute."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]

    assert names == ["Counting", "Sealing", "Labeling", "Carton Packing"]
    assert [s.process_time_min for s in result.station_patches] == [1.2, 3.0, 0.8, 1.0]
    assert result.station_patches[0].servers == 2
    assert "Then" not in names
    assert "Next" not in names
    assert "Finally" not in names


def test_parse_bracket_line_with_scrap_decision_keeps_four_real_steps() -> None:
    text = (
        "Cutting takes 2 minutes. "
        "Drilling takes 3 minutes. "
        "Deburring takes 1 minute. "
        "Inspection takes 1.5 minutes. "
        "If parts fail inspection, they are scrapped. "
        "We run 8 hours a day."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]

    assert names == ["Cutting", "Drilling", "Deburring", "Inspection"]
    assert "If Parts Fail Inspection" not in names
    assert "Scrapped" not in names
    assert result.horizon_min == 480.0
    assert result.rework_links
    assert result.rework_links[0].from_step == "Inspection"
    assert result.rework_links[0].to_step == "Scrap Exit"
    assert result.process_graph is not None
    graph_edges = [(e.from_step, e.to_step, e.edge_type) for e in result.process_graph.edges]
    assert ("Inspection", "Scrap Exit", "scrap_fail") in graph_edges


def test_led_bulb_resource_sentence_does_not_create_fake_station() -> None:
    text = (
        "Mounting takes 2 minutes. "
        "Soldering takes 4 minutes. "
        "There is only 1 soldering station. "
        "Testing takes 3 minutes. "
        "Packaging takes 1.5 minutes."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]

    assert names == ["Mounting", "Soldering", "Testing", "Packaging"]
    assert "There Only Soldering" not in names
    by_name = {s.name: s for s in result.station_patches}
    assert by_name["Soldering"].servers == 1


def test_biscuit_named_resource_sentence_attaches_to_counting_not_new_station() -> None:
    text = (
        "Counting takes 1.2 minutes. "
        "Sealing takes 3 minutes. "
        "We have 2 counting machines."
    )

    result = parse_message(text)
    names = [s.name for s in result.station_patches]

    assert names == ["Counting", "Sealing"]
    by_name = {s.name: s for s in result.station_patches}
    assert by_name["Counting"].servers == 2


def test_coffee_line_merges_named_time_sentences_without_duplicate_steps() -> None:
    text = (
        "Coffee filling machine. "
        "Filling takes 1.5 minutes. "
        "There is only 1 filling station. "
        "Lid sealing machine. "
        "Sealing takes 1.0 minute. "
        "We have 2 sealing machines in parallel. "
        "Tray packing. "
        "Packing takes 2.0 minutes. "
        "There is only 1 tray packing station."
    )

    result = parse_message(text)

    names = [s.name for s in result.station_patches]
    assert names == ["Filling", "Sealing", "Tray Packing"]

    by_name = {s.name: s for s in result.station_patches}
    assert by_name["Filling"].process_time_min == 1.5
    assert by_name["Filling"].servers == 1
    assert by_name["Sealing"].process_time_min == 1.0
    assert by_name["Sealing"].servers == 2
    assert by_name["Tray Packing"].process_time_min == 2.0
    assert by_name["Tray Packing"].servers == 1
