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
        "Packing And Shipping",
    ]

    assert result.station_patches[0].process_time_min == 12
    assert result.station_patches[0].servers == 1
    assert result.station_patches[0].defect_rate == 0.04
    assert result.station_patches[4].defect_rate == 0.005
