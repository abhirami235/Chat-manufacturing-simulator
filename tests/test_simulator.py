from app.models import ProcessSpec, StationSpec
from app.simulator import run_simulation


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
