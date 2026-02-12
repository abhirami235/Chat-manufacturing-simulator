from app.assistant import ConversationManager


def test_unknown_reply_runs_simulation_with_defaults_and_waits_for_improvement_choice() -> None:
    manager = ConversationManager()

    first = manager.handle_chat("s1", "Cutting 2 min -> Welding 4 min")
    assert first.needs_followup is True

    second = manager.handle_chat("s1", "not sure")
    assert second.can_simulate is True
    assert second.simulation is not None
    assert second.extracted_process.interarrival_min is not None
    assert second.extracted_process.horizon_min == 480.0
    assert len(second.simulation.assumptions_used) >= 2
    assert second.simulation.benchmark_profile != ""
    assert len(second.simulation.improvement_plan) > 0
    assert second.awaiting_improvement_confirmation is True
    assert "Reply 'yes' or 'no'" in second.reply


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
