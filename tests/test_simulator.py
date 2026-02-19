from app.models import ProcessSpec, StationSpec
from app.parser import parse_message
from app.simulator import build_process_graph, run_simulation


def test_simulation_returns_core_metrics() -> None:
    process = ProcessSpec(
        stations=[
            StationSpec(name="Cutting", process_time_min=1.2, servers=1),
            StationSpec(name="Welding", process_time_min=2.0, servers=1),
            StationSpec(name="Painting", process_time_min=1.5, servers=1),
        ],
        interarrival_min=1.0,
        horizon_min=480,
        replications=8,
    )

    summary = run_simulation(process)

    assert summary.throughput_mean > 0
    assert summary.avg_cycle_time_min > 0
    assert len(summary.station_metrics) == 3
    assert summary.bottleneck_station in {"Cutting", "Welding", "Painting"}
    assert summary.benchmark_profile != ""
    assert len(summary.benchmark_notes) > 0
    assert len(summary.improvement_plan) > 0
    assert summary.time_series is not None
    assert len(summary.time_series.points) > 0


def test_simulation_uses_batch_thermal_benchmark_when_heat_step_present() -> None:
    process = ProcessSpec(
        stations=[
            StationSpec(name="Machining", process_time_min=12.0, servers=1),
            StationSpec(name="Heat Treatment", process_time_min=45.0, servers=1),
            StationSpec(name="Inspection", process_time_min=10.0, servers=1),
        ],
        interarrival_min=20.0,
        horizon_min=480,
        replications=5,
    )

    summary = run_simulation(process)

    assert "Batch + Thermal" in summary.benchmark_profile


def test_charger_graph_order_edges_and_bottleneck() -> None:
    text = (
        "We assemble mobile chargers in small production. "
        "The operator inserts the circuit board into the casing. "
        "It takes about 2 minutes. "
        "Then the operator does soldering and wiring. "
        "This takes around 4 minutes. "
        "After that, units go to testing. "
        "It takes 3 minutes. "
        "Finally, good units go to packaging, which takes 1.5 minutes. "
        "If they fail, they go back to soldering."
    )

    parsed = parse_message(text)
    process = ProcessSpec(
        stations=[
            StationSpec(
                name=p.name,
                process_time_min=p.process_time_min,
                servers=p.servers or 1,
            )
            for p in parsed.station_patches
        ],
        rework_links=parsed.rework_links,
        interarrival_min=1.0,
        horizon_min=480.0,
        replications=12,
    )

    graph = build_process_graph(process)
    assert graph["stations"] == ["PCB Insertion", "Soldering & Wiring", "Testing", "Packaging"]
    assert graph["main_edges"] == [
        ("PCB Insertion", "Soldering & Wiring"),
        ("Soldering & Wiring", "Testing"),
        ("Testing", "Packaging"),
    ]
    assert graph["rework_edges"] == [("Testing", "Soldering & Wiring")]

    summary = run_simulation(process)
    assert summary.bottleneck_station == "Soldering & Wiring"


def test_biscuit_packing_line_identifies_sealing_bottleneck_with_parallel_counting() -> None:
    text = (
        "In biscuit packing, trays go to counting. "
        "It takes 1.2 minutes. "
        "We have 2 counting machines working in parallel. "
        "Then units go to sealing, which takes 3 minutes. "
        "Next, go to labeling. It takes 0.8 minutes. "
        "Finally go to carton packing, which takes 1.0 minute. "
        "Parts arrive every 1 minute. Simulate for 8 hours."
    )

    parsed = parse_message(text)
    process = ProcessSpec(
        stations=[
            StationSpec(
                name=p.name,
                process_time_min=p.process_time_min,
                servers=p.servers or 1,
            )
            for p in parsed.station_patches
        ],
        interarrival_min=parsed.interarrival_min,
        horizon_min=parsed.horizon_min,
        replications=12,
    )

    summary = run_simulation(process)
    assert summary.bottleneck_station == "Sealing"


def test_scrap_scenario_graph_shows_fail_branch_to_scrap_exit() -> None:
    text = (
        "Cutting takes 2 minutes. "
        "Drilling takes 3 minutes. "
        "Deburring takes 1 minute. "
        "Inspection takes 1.5 minutes. "
        "If parts fail inspection, they are scrapped. "
        "Parts arrive every 2 minutes. Simulate 8 hours."
    )

    parsed = parse_message(text)
    process = ProcessSpec(
        stations=[
            StationSpec(
                name=p.name,
                process_time_min=p.process_time_min,
                servers=p.servers or 1,
            )
            for p in parsed.station_patches
        ],
        rework_links=parsed.rework_links,
        interarrival_min=parsed.interarrival_min,
        horizon_min=parsed.horizon_min,
        replications=12,
    )

    graph = build_process_graph(process)
    assert ("Inspection", "Scrap Exit") in graph["scrap_edges"]
    assert ("Inspection", "Deburring") not in graph["rework_edges"]
