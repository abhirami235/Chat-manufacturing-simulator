from app.assistant import ConversationManager


def test_estimate_reply_runs_simulation_with_defaults_and_waits_for_improvement_choice() -> None:
    manager = ConversationManager()

    first = manager.handle_chat("s1", "Cutting 2 min -> Welding 4 min")
    assert first.needs_followup is True

    second = manager.handle_chat("s1", "estimate")
    assert second.can_simulate is True
    assert second.simulation is not None
    assert second.extracted_process.interarrival_min is not None
    assert second.extracted_process.horizon_min == 480.0
    assert len(second.simulation.assumptions_used) >= 2
    assert second.simulation.benchmark_profile != ""
    assert len(second.simulation.improvement_plan) > 0
    assert second.awaiting_improvement_confirmation is True
    assert "Reply 'yes' or 'no'" in second.reply
    assert "Top ways to improve this process" in second.reply


def test_not_sure_does_not_auto_estimate_arrival_or_horizon() -> None:
    manager = ConversationManager()

    first = manager.handle_chat("s4", "Cutting 2 min -> Welding 4 min")
    assert first.needs_followup is True

    second = manager.handle_chat("s4", "not sure")
    assert second.can_simulate is False
    assert second.needs_followup is True
    assert second.extracted_process.interarrival_min is None
    assert second.extracted_process.horizon_min is None
    assert "reply 'estimate'" in second.reply.lower()


def test_yes_after_baseline_returns_improved_simulation() -> None:
    manager = ConversationManager()

    manager.handle_chat(
        "s2",
        "Cutting 2 min -> Welding 4 min -> Paint 3 min. Parts arrive every 2 minutes. Simulate for 8 hours.",
    )
    improved = manager.handle_chat("s2", "yes")

    assert improved.can_simulate is True
    assert improved.simulation is not None
    assert improved.improved_simulation is not None
    assert len(improved.improvement_changes) > 0
    assert improved.awaiting_improvement_confirmation is False
    assert "Improved simulation complete" in improved.reply
    assert improved.simulation.time_series is not None
    assert improved.improved_simulation.time_series is not None


def test_unknown_reply_without_stages_still_asks_for_stage_names() -> None:
    manager = ConversationManager()

    response = manager.handle_chat("s3", "not sure")
    assert response.needs_followup is True
    assert response.can_simulate is False
    assert "step" in response.reply.lower()


def test_estimate_applies_only_to_real_steps_not_rule_connector_resource_lines() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s5",
        "Cutting. There are two machines working in parallel. "
        "After cutting go to inspection. "
        "Sometimes parts fail inspection and go back to cutting. "
        "We run 8 hours a day.",
    )
    assert first.needs_followup is True
    assert [s.name for s in first.extracted_process.stations] == ["Cutting", "Inspection"]
    assert first.extracted_process.stations[0].servers == 2

    second = manager.handle_chat("s5", "estimate")
    assert second.can_simulate is True
    assert [s.name for s in second.extracted_process.stations] == ["Cutting", "Inspection"]
    assert second.extracted_process.stations[0].process_time_min is not None
    assert second.extracted_process.stations[1].process_time_min is not None


def test_new_process_definition_resets_previous_model_state_in_same_session() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s6",
        "Printing 4 min -> Heat Pressing 6 min -> Rinsing 2 min. "
        "Parts arrive every 2 minutes. Simulate for 8 hours.",
    )
    assert first.can_simulate is True

    second = manager.handle_chat(
        "s6",
        "Cutting 2 min -> Drilling 3 min -> Deburring 1 min. "
        "Parts arrive every 1.5 minutes. Simulate for 8 hours.",
    )
    assert second.can_simulate is True
    assert second.simulation is not None

    names = [s.name for s in second.extracted_process.stations]
    assert names == ["Cutting", "Drilling", "Deburring"]
    assert "Printing" not in names
    assert "Heat Pressing" not in names
    assert "Rinsing" not in names

    metric_names = [m.name for m in second.simulation.station_metrics]
    assert metric_names == ["Cutting", "Drilling", "Deburring"]


def test_arrival_reply_every_one_minute_sets_interarrival_without_creating_every_station() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s7",
        "Cutting 2 min -> Drilling 3 min -> Deburring 1 min. Simulate for 8 hours.",
    )
    assert first.needs_followup is True
    assert first.can_simulate is False
    assert first.extracted_process.interarrival_min is None

    second = manager.handle_chat("s7", "every 1 minute")
    assert second.can_simulate is True
    assert second.needs_followup is False
    assert second.extracted_process.interarrival_min == 1.0
    assert "arrival" not in (second.followup_question or "").lower()

    names = [s.name for s in second.extracted_process.stations]
    assert names == ["Cutting", "Drilling", "Deburring"]
    assert "Every" not in names


def test_arrival_reply_rate_per_hour_sets_interarrival_without_adding_station() -> None:
    manager = ConversationManager()

    manager.handle_chat(
        "s8",
        "Cutting 2 min -> Drilling 3 min -> Deburring 1 min. Simulate for 8 hours.",
    )
    second = manager.handle_chat("s8", "30 per hour")

    assert second.can_simulate is True
    assert second.needs_followup is False
    assert second.extracted_process.interarrival_min == 2.0

    names = [s.name for s in second.extracted_process.stations]
    assert names == ["Cutting", "Drilling", "Deburring"]


def test_bracket_then_charger_run_resets_model_and_keeps_only_charger_stations() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s9",
        "Cutting 2 min -> Drilling 3 min -> Deburring 1 min -> Inspection 1 min. "
        "Parts arrive every 2 minutes. Simulate for 8 hours.",
    )
    assert first.can_simulate is True

    second = manager.handle_chat(
        "s9",
        "PCB insertion takes 2 minutes. "
        "Soldering and wiring takes 4 minutes. "
        "Testing takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "If testing fails, it goes back to soldering. "
        "Parts arrive every 1 minute. Simulate for 8 hours.",
    )
    assert second.can_simulate is False
    assert second.needs_followup is True
    assert second.followup_question is not None
    assert "fail/rework rate" in second.followup_question.lower()

    third = manager.handle_chat("s9", "estimate")
    assert third.can_simulate is True
    assert third.simulation is not None

    names = [s.name for s in third.extracted_process.stations]
    assert names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]

    for old_name in ["Cutting", "Drilling", "Deburring", "Inspection"]:
        assert old_name not in names

    metric_names = [m.name for m in third.simulation.station_metrics]
    assert metric_names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]

    assert third.extracted_process.rework_links
    assert third.extracted_process.rework_links[0].from_step == "Testing"
    assert third.extracted_process.rework_links[0].to_step == "Soldering & Wiring"


def test_single_missing_step_time_numeric_reply_updates_step_and_exits_followup() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s10",
        "PCB insertion takes 2 minutes. "
        "Soldering and wiring takes 4 minutes. "
        "Testing. "
        "Packaging takes 1.5 minutes. "
        "Parts arrive every 1 minute. Simulate for 8 hours.",
    )
    assert first.needs_followup is True
    assert first.followup_question is not None
    assert "How long does Testing take?" in first.followup_question

    second = manager.handle_chat("s10", "1 minute")
    assert second.needs_followup is False
    assert second.can_simulate is True

    times = {s.name: s.process_time_min for s in second.extracted_process.stations}
    assert times["Testing"] == 1.0


def test_single_missing_step_time_plain_number_reply_updates_step() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s11",
        "PCB insertion takes 2 minutes. "
        "Soldering and wiring takes 4 minutes. "
        "Testing. "
        "Packaging takes 1.5 minutes. "
        "Parts arrive every 1 minute. Simulate for 8 hours.",
    )
    assert first.needs_followup is True

    second = manager.handle_chat("s11", "1")
    assert second.needs_followup is False
    assert second.can_simulate is True

    times = {s.name: s.process_time_min for s in second.extracted_process.stations}
    assert times["Testing"] == 1.0


def test_charger_with_all_step_times_does_not_ask_for_step_time_again() -> None:
    manager = ConversationManager()

    response = manager.handle_chat(
        "s12",
        "We assemble mobile chargers in small production. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "Sometimes units fail testing and go back to soldering.",
    )

    assert response.needs_followup is True
    assert response.followup_question is not None
    assert "how long does" not in response.followup_question.lower()
    assert "fail/rework rate" in response.followup_question.lower() or "arrive" in response.followup_question.lower()

    names = [s.name for s in response.extracted_process.stations]
    assert names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]


def test_multiple_missing_times_are_collected_one_at_a_time() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s13",
        "Cutting. Drilling. Deburring. Parts arrive every 1 minute. Simulate for 8 hours.",
    )
    assert first.needs_followup is True
    assert first.followup_question is not None
    assert first.followup_question.startswith("How long does Cutting take?")

    second = manager.handle_chat("s13", "2")
    assert second.needs_followup is True
    assert second.followup_question is not None
    assert second.followup_question.startswith("How long does Drilling take?")

    third = manager.handle_chat("s13", "3")
    assert third.needs_followup is True
    assert third.followup_question is not None
    assert third.followup_question.startswith("How long does Deburring take?")

    fourth = manager.handle_chat("s13", "1")
    assert fourth.needs_followup is False
    assert fourth.can_simulate is True

    times = {s.name: s.process_time_min for s in fourth.extracted_process.stations}
    assert times["Cutting"] == 2.0
    assert times["Drilling"] == 3.0
    assert times["Deburring"] == 1.0


def test_fail_rate_followup_parses_only_fail_rate_without_new_stations() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s14",
        "PCB insertion takes 2 minutes. "
        "Soldering and wiring takes 4 minutes. "
        "Testing takes 3 minutes. "
        "Packaging takes 1.5 minutes. "
        "If testing fails, it goes back to soldering. "
        "Parts arrive every 1 minute. Simulate for 8 hours.",
    )
    assert first.needs_followup is True
    assert first.followup_question is not None
    assert "fail/rework rate" in first.followup_question.lower()

    second = manager.handle_chat("s14", "5%")
    assert second.needs_followup is False
    assert second.can_simulate is True

    names = [s.name for s in second.extracted_process.stations]
    assert names == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]

    testing = next(s for s in second.extracted_process.stations if s.name == "Testing")
    assert abs(testing.defect_rate - 0.05) < 1e-9


def test_resource_only_sentence_does_not_create_fake_step_or_time_followup() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s15",
        "Mounting takes 2 minutes. "
        "Soldering takes 4 minutes. "
        "There is only 1 soldering station. "
        "Testing takes 3 minutes. "
        "Packaging takes 1.5 minutes. "
        "Simulate for 8 hours.",
    )

    names = [s.name for s in first.extracted_process.stations]
    assert names == ["Mounting", "Soldering", "Testing", "Packaging"]
    assert "There Only Soldering" not in names

    soldering = next(s for s in first.extracted_process.stations if s.name == "Soldering")
    assert soldering.servers == 1

    assert first.needs_followup is True
    assert first.followup_question is not None
    assert "how long does" not in first.followup_question.lower()
    assert "enter your line" in first.followup_question.lower()


def test_coffee_line_with_extracted_times_does_not_ask_step_time_again() -> None:
    manager = ConversationManager()

    first = manager.handle_chat(
        "s16",
        "Coffee filling machine. "
        "Filling takes 1.5 minutes. "
        "There is only 1 filling station. "
        "Lid sealing machine. "
        "Sealing takes 1.0 minute. "
        "We have 2 sealing machines in parallel. "
        "Tray packing. "
        "Packing takes 2.0 minutes. "
        "There is only 1 tray packing station. "
        "Simulate for 8 hours.",
    )

    names = [s.name for s in first.extracted_process.stations]
    assert names == ["Filling", "Sealing", "Tray Packing"]
    assert first.needs_followup is True
    assert first.followup_question is not None
    assert "how long does" not in first.followup_question.lower()
    assert "enter your line" in first.followup_question.lower()
