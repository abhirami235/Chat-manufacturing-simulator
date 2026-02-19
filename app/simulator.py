from __future__ import annotations

import heapq
import random
import re
import statistics
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

from .models import (
    ProcessSpec,
    SimulationSeries,
    SimulationSeriesPoint,
    SimulationSummary,
    StationMetrics,
)


DEFAULT_CV = 0.2


@dataclass
class _RunOutput:
    throughput: int
    avg_cycle_time_min: float
    wip_at_horizon: int
    station_metrics: List[StationMetrics]
    snapshots: List[Tuple[float, int, int]]


@dataclass(frozen=True)
class _BenchmarkProfile:
    name: str
    utilization_target_low: float
    utilization_target_high: float
    overload_utilization: float
    avg_queue_target: float
    wait_ratio_target: float
    defect_rate_target: float
    wip_ratio_target: float


BENCHMARK_PROFILES = {
    "high_volume": _BenchmarkProfile(
        name="High-Volume Discrete Assembly",
        utilization_target_low=0.70,
        utilization_target_high=0.85,
        overload_utilization=0.90,
        avg_queue_target=1.0,
        wait_ratio_target=0.8,
        defect_rate_target=0.02,
        wip_ratio_target=0.25,
    ),
    "job_shop": _BenchmarkProfile(
        name="Machining / High-Mix Job Shop",
        utilization_target_low=0.65,
        utilization_target_high=0.82,
        overload_utilization=0.88,
        avg_queue_target=2.0,
        wait_ratio_target=1.4,
        defect_rate_target=0.03,
        wip_ratio_target=0.40,
    ),
    "batch_thermal": _BenchmarkProfile(
        name="Batch + Thermal Processing",
        utilization_target_low=0.60,
        utilization_target_high=0.82,
        overload_utilization=0.90,
        avg_queue_target=2.5,
        wait_ratio_target=2.0,
        defect_rate_target=0.025,
        wip_ratio_target=0.45,
    ),
    "general": _BenchmarkProfile(
        name="General Discrete Manufacturing",
        utilization_target_low=0.65,
        utilization_target_high=0.85,
        overload_utilization=0.90,
        avg_queue_target=1.8,
        wait_ratio_target=1.2,
        defect_rate_target=0.025,
        wip_ratio_target=0.35,
    ),
}


@dataclass
class _BenchmarkIssue:
    priority: int
    finding: str
    action: str


def _sample_service_time(mean_min: float, rng: random.Random, cv: float = DEFAULT_CV) -> float:
    if mean_min <= 0:
        return 0.0
    shape = 1.0 / (cv * cv)
    scale = mean_min / shape
    return max(0.01, rng.gammavariate(shape, scale))


def _sample_interarrival(mean_min: float, rng: random.Random) -> float:
    if mean_min <= 0:
        return 0.0
    return max(0.001, rng.expovariate(1.0 / mean_min))


def _normalize_station_key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _station_tokens(name: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", _normalize_station_key(name)))
    return {t for t in tokens if t not in {"and", "the", "step", "station", "process", "line"}}


def _resolve_station_index(station_names: List[str], target: str) -> Optional[int]:
    target_key = _normalize_station_key(target)
    if not target_key:
        return None

    for idx, name in enumerate(station_names):
        if _normalize_station_key(name) == target_key:
            return idx

    for idx, name in enumerate(station_names):
        name_key = _normalize_station_key(name)
        if target_key in name_key or name_key in target_key:
            return idx

    target_tokens = _station_tokens(target_key)
    if target_tokens:
        best_idx = None
        best_score = 0.0
        for idx, name in enumerate(station_names):
            tokens = _station_tokens(name)
            if not tokens:
                continue
            overlap = len(target_tokens & tokens)
            if overlap == 0:
                continue
            score = overlap / max(1, len(target_tokens))
            if score > best_score:
                best_score = score
                best_idx = idx
        if best_idx is not None and best_score >= 0.5:
            return best_idx

    return None


def build_process_graph(process: ProcessSpec) -> Dict[str, object]:
    station_names = [s.name for s in process.stations]
    main_edges: List[Tuple[str, str]] = []
    rework_edges: List[Tuple[str, str]] = []
    scrap_edges: List[Tuple[str, str]] = []

    for idx in range(len(station_names) - 1):
        main_edges.append((station_names[idx], station_names[idx + 1]))

    seen_rework = set()
    for link in process.rework_links:
        from_idx = _resolve_station_index(station_names, link.from_step)
        to_idx = _resolve_station_index(station_names, link.to_step)
        if from_idx is None:
            continue
        if to_idx is None:
            if re.search(r"\b(?:scrap|reject|discard|removed?)\b", link.to_step, re.IGNORECASE):
                edge = (station_names[from_idx], "Scrap Exit")
                if edge not in scrap_edges:
                    scrap_edges.append(edge)
            continue
        if from_idx == to_idx:
            continue
        edge = (station_names[from_idx], station_names[to_idx])
        if edge in seen_rework:
            continue
        seen_rework.add(edge)
        rework_edges.append(edge)

    return {
        "stations": station_names,
        "main_edges": main_edges,
        "rework_edges": rework_edges,
        "scrap_edges": scrap_edges,
    }


def _build_routing_maps(process: ProcessSpec) -> Tuple[Dict[int, Optional[int]], Dict[int, int]]:
    station_names = [s.name for s in process.stations]
    main_next: Dict[int, Optional[int]] = {
        idx: (idx + 1 if idx + 1 < len(station_names) else None) for idx in range(len(station_names))
    }
    rework_to: Dict[int, int] = {}

    for link in process.rework_links:
        from_idx = _resolve_station_index(station_names, link.from_step)
        to_idx = _resolve_station_index(station_names, link.to_step)
        if from_idx is None or to_idx is None or from_idx == to_idx:
            continue
        # One fail-route per station in this MVP model.
        if from_idx not in rework_to:
            rework_to[from_idx] = to_idx

    return main_next, rework_to


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    if len(sorted_vals) == 1:
        return sorted_vals[0]

    rank = p * (len(sorted_vals) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_vals) - 1)
    weight = rank - low
    return sorted_vals[low] * (1 - weight) + sorted_vals[high] * weight


def _build_sample_times(horizon: float, sample_interval: float) -> List[float]:
    if horizon <= 0:
        return [0.0]

    times: List[float] = [0.0]
    t = sample_interval
    # Keep a small epsilon so floating-point drift does not skip the end point.
    while t < horizon - 1e-9:
        times.append(round(t, 6))
        t += sample_interval
    if not times or times[-1] != horizon:
        times.append(float(horizon))
    return times


def _sample_points_from_snapshots(
    snapshots: List[Tuple[float, int, int]],
    horizon: float,
    sample_interval: float,
) -> List[SimulationSeriesPoint]:
    if not snapshots:
        snapshots = [(0.0, 0, 0)]

    snapshots = sorted(snapshots, key=lambda x: x[0])
    sample_times = _build_sample_times(horizon, sample_interval)

    points: List[SimulationSeriesPoint] = []
    idx = 0
    for t in sample_times:
        while idx + 1 < len(snapshots) and snapshots[idx + 1][0] <= t:
            idx += 1
        _, throughput, wip = snapshots[idx]
        points.append(
            SimulationSeriesPoint(
                minute=float(t),
                throughput=float(throughput),
                wip=float(wip),
            )
        )

    return points


def _simulate_once(process: ProcessSpec, seed: int) -> _RunOutput:
    rng = random.Random(seed)
    stations = process.stations
    n = len(stations)
    horizon = process.horizon_min or 480.0
    interarrival = process.interarrival_min or 1.0
    main_next, rework_to = _build_routing_maps(process)

    busy = [0] * n
    queues: List[Deque[Tuple[int, float]]] = [deque() for _ in range(n)]

    processed = [0] * n
    dropped = [0] * n
    defected = [0] * n

    busy_area = [0.0] * n
    queue_area = [0.0] * n
    queue_last_t = [0.0] * n
    wait_time_sum = [0.0] * n

    throughput = 0
    cycle_times: List[float] = []

    entities_entry_time: Dict[int, float] = {}
    entity_rework_goal: Dict[int, Tuple[int, int]] = {}
    next_entity_id = 0
    current_wip = 0
    wip_at_horizon = 0
    horizon_snapshotted = False
    snapshots: List[Tuple[float, int, int]] = [(0.0, 0, 0)]

    event_counter = 0
    events: List[Tuple[float, int, str, int, int]] = []
    heapq.heappush(events, (0.0, event_counter, "system_arrival", 0, -1))

    def record_snapshot(now: float) -> None:
        if now <= horizon:
            snapshots.append((float(now), int(throughput), int(current_wip)))

    def update_queue_area(station_idx: int, now: float) -> None:
        upper = min(now, horizon)
        lower = min(queue_last_t[station_idx], horizon)
        if upper > lower:
            queue_area[station_idx] += len(queues[station_idx]) * (upper - lower)
        queue_last_t[station_idx] = now

    def start_service(station_idx: int, entity_id: int, now: float, station_arrival_t: float) -> None:
        nonlocal event_counter
        station = stations[station_idx]

        wait_time_sum[station_idx] += max(0.0, now - station_arrival_t)

        service_t = _sample_service_time(station.process_time_min or 1.0, rng)
        busy[station_idx] += 1

        if now < horizon:
            busy_area[station_idx] += max(0.0, min(now + service_t, horizon) - now)

        event_counter += 1
        heapq.heappush(
            events,
            (now + service_t, event_counter, "station_departure", station_idx, entity_id),
        )

    def try_accept_to_station(station_idx: int, entity_id: int, now: float) -> None:
        nonlocal current_wip
        station = stations[station_idx]

        if busy[station_idx] < station.servers and not queues[station_idx]:
            start_service(station_idx, entity_id, now, now)
            return

        if station.queue_capacity is not None and len(queues[station_idx]) >= station.queue_capacity:
            dropped[station_idx] += 1
            current_wip -= 1
            entities_entry_time.pop(entity_id, None)
            return

        update_queue_area(station_idx, now)
        queues[station_idx].append((entity_id, now))

    while events:
        now, _, event_type, station_idx, entity_id = heapq.heappop(events)

        if not horizon_snapshotted and now > horizon:
            wip_at_horizon = current_wip
            horizon_snapshotted = True
            break

        if event_type == "system_arrival":
            if now > horizon:
                continue

            entity_id = next_entity_id
            next_entity_id += 1
            entities_entry_time[entity_id] = now
            current_wip += 1
            try_accept_to_station(0, entity_id, now)

            next_arrival = now + _sample_interarrival(interarrival, rng)
            if next_arrival <= horizon:
                event_counter += 1
                heapq.heappush(events, (next_arrival, event_counter, "system_arrival", 0, -1))
            record_snapshot(now)
            continue

        if event_type != "station_departure":
            continue

        busy[station_idx] = max(0, busy[station_idx] - 1)
        processed[station_idx] += 1

        while queues[station_idx] and busy[station_idx] < stations[station_idx].servers:
            update_queue_area(station_idx, now)
            queued_entity_id, queued_arrival = queues[station_idx].popleft()
            start_service(station_idx, queued_entity_id, now, queued_arrival)

        defect_rate = stations[station_idx].defect_rate
        if defect_rate > 0 and rng.random() < defect_rate:
            defected[station_idx] += 1
            rework_target_idx = rework_to.get(station_idx)
            if rework_target_idx is not None:
                # Route failed unit to rework target, then send it back to the
                # quality gate after one rework operation.
                entity_rework_goal[entity_id] = (rework_target_idx, station_idx)
                try_accept_to_station(rework_target_idx, entity_id, now)
            else:
                entity_rework_goal.pop(entity_id, None)
                current_wip -= 1
                entities_entry_time.pop(entity_id, None)
            record_snapshot(now)
            continue

        rework_goal = entity_rework_goal.get(entity_id)
        if rework_goal is not None and station_idx == rework_goal[0]:
            next_station_idx = rework_goal[1]
            entity_rework_goal.pop(entity_id, None)
        else:
            next_station_idx = main_next.get(station_idx)
        if next_station_idx is None:
            entry_t = entities_entry_time.pop(entity_id, now)
            entity_rework_goal.pop(entity_id, None)
            current_wip -= 1
            if now <= horizon:
                throughput += 1
                cycle_times.append(max(0.0, now - entry_t))
            record_snapshot(now)
            continue

        try_accept_to_station(next_station_idx, entity_id, now)
        record_snapshot(now)

    if not horizon_snapshotted:
        wip_at_horizon = current_wip

    # Finalize queue-time integration up to the horizon for all stations.
    for i in range(n):
        update_queue_area(i, horizon)

    if not snapshots or snapshots[-1][0] < horizon:
        snapshots.append((float(horizon), int(throughput), int(wip_at_horizon)))

    station_metrics: List[StationMetrics] = []
    for i, station in enumerate(stations):
        utilization = 0.0
        if station.servers > 0 and horizon > 0:
            utilization = busy_area[i] / (horizon * station.servers)

        avg_queue = queue_area[i] / horizon if horizon > 0 else 0.0
        avg_wait = wait_time_sum[i] / processed[i] if processed[i] > 0 else 0.0

        station_metrics.append(
            StationMetrics(
                name=station.name,
                utilization=max(0.0, min(1.0, utilization)),
                avg_wait_min=avg_wait,
                avg_queue_len=avg_queue,
                processed_jobs=processed[i],
                dropped_jobs=dropped[i],
                defected_jobs=defected[i],
            )
        )

    return _RunOutput(
        throughput=throughput,
        avg_cycle_time_min=statistics.fmean(cycle_times) if cycle_times else 0.0,
        wip_at_horizon=wip_at_horizon,
        station_metrics=station_metrics,
        snapshots=snapshots,
    )


def _dedupe_lines(items: List[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _select_benchmark_profile(process: ProcessSpec) -> tuple[_BenchmarkProfile, List[str]]:
    cycle_times = [s.process_time_min for s in process.stations if s.process_time_min is not None]
    station_names = " ".join([s.name.lower() for s in process.stations])

    if any(k in station_names for k in ["heat", "furnace", "temper", "anneal", "cure"]):
        return (
            BENCHMARK_PROFILES["batch_thermal"],
            ["Detected thermal/batch-like steps (for example heat treatment), so batch-processing benchmarks were used."],
        )

    if cycle_times and len(process.stations) >= 5 and statistics.median(cycle_times) <= 8.0:
        return (
            BENCHMARK_PROFILES["high_volume"],
            ["Detected many short-cycle stages, so high-volume assembly benchmarks were used."],
        )

    if cycle_times and (max(cycle_times) >= 25.0 or statistics.median(cycle_times) >= 12.0):
        return (
            BENCHMARK_PROFILES["job_shop"],
            ["Detected longer cycle times, so high-mix machining/job-shop benchmarks were used."],
        )

    return (
        BENCHMARK_PROFILES["general"],
        ["Used general discrete manufacturing benchmarks (balanced line reference ranges)."],
    )


def _line_defect_rate(summary: SimulationSummary) -> float:
    total_processed = sum(m.processed_jobs for m in summary.station_metrics)
    total_defected = sum(m.defected_jobs for m in summary.station_metrics)
    if total_processed <= 0:
        return 0.0
    return total_defected / total_processed


def _throughput_variability(summary: SimulationSummary) -> float:
    if summary.throughput_mean <= 0:
        return 0.0
    return max(0.0, (summary.throughput_p90 - summary.throughput_p10) / summary.throughput_mean)


def _benchmark_analysis(
    summary: SimulationSummary,
    process: ProcessSpec,
) -> tuple[str, List[str], List[str], List[str]]:
    profile, profile_notes = _select_benchmark_profile(process)

    notes = list(profile_notes)
    notes.append(
        "Benchmark targets are based on common real-world operating ranges used in lean/OEE programs "
        "for utilization, queueing, quality loss, and end-of-shift WIP."
    )
    notes.append(
        "Target ranges: bottleneck utilization "
        f"{profile.utilization_target_low*100:.0f}% to {profile.utilization_target_high*100:.0f}%, "
        f"avg queue <= {profile.avg_queue_target:.1f}, defect <= {profile.defect_rate_target*100:.1f}%, "
        f"WIP/throughput <= {profile.wip_ratio_target:.2f}."
    )

    if not summary.station_metrics:
        return profile.name, notes, ["No stage metrics were produced."], ["Add stage definitions and rerun simulation."]

    issues: List[_BenchmarkIssue] = []

    bottleneck = next(
        (s for s in summary.station_metrics if s.name == summary.bottleneck_station),
        None,
    )
    if bottleneck is not None:
        if bottleneck.utilization > profile.overload_utilization:
            issues.append(
                _BenchmarkIssue(
                    priority=1,
                    finding=(
                        f"Bottleneck load at {bottleneck.name} is {bottleneck.utilization*100:.1f}%, "
                        f"above the {profile.overload_utilization*100:.0f}% overload threshold."
                    ),
                    action=(
                        f"Add one machine/operator at {bottleneck.name} or reduce its cycle time by 10-20%."
                    ),
                )
            )
        elif bottleneck.utilization > profile.utilization_target_high:
            issues.append(
                _BenchmarkIssue(
                    priority=2,
                    finding=(
                        f"Bottleneck load at {bottleneck.name} is {bottleneck.utilization*100:.1f}%, "
                        f"above the benchmark target band ({profile.utilization_target_low*100:.0f}-{profile.utilization_target_high*100:.0f}%)."
                    ),
                    action=(
                        f"Protect {bottleneck.name} with extra capacity during peaks and reduce minor stops there."
                    ),
                )
            )

    max_queue_station = max(summary.station_metrics, key=lambda s: s.avg_queue_len, default=None)
    if max_queue_station and max_queue_station.avg_queue_len > profile.avg_queue_target:
        issues.append(
            _BenchmarkIssue(
                priority=2,
                finding=(
                    f"Largest average queue is before/at {max_queue_station.name} ({max_queue_station.avg_queue_len:.1f}), "
                    f"higher than the benchmark target <= {profile.avg_queue_target:.1f}."
                ),
                action=(
                    f"Balance upstream cycle times or add temporary capacity near {max_queue_station.name} to reduce waiting line buildup."
                ),
            )
        )

    wait_ratios: List[Tuple[str, float]] = []
    for station, metric in zip(process.stations, summary.station_metrics):
        if station.process_time_min is None or station.process_time_min <= 0:
            continue
        wait_ratios.append((metric.name, metric.avg_wait_min / station.process_time_min))

    if wait_ratios:
        worst_wait_name, worst_wait_ratio = max(wait_ratios, key=lambda x: x[1])
        if worst_wait_ratio > profile.wait_ratio_target:
            issues.append(
                _BenchmarkIssue(
                    priority=2,
                    finding=(
                        f"At {worst_wait_name}, average waiting time is {worst_wait_ratio:.2f}x of process time, "
                        f"above target <= {profile.wait_ratio_target:.2f}x."
                    ),
                    action=(
                        f"Reduce batching and release work in smaller intervals before {worst_wait_name}."
                    ),
                )
            )

    defect_rate = _line_defect_rate(summary)
    if defect_rate > profile.defect_rate_target:
        issues.append(
            _BenchmarkIssue(
                priority=2,
                finding=(
                    f"Estimated quality loss is {defect_rate*100:.2f}%, above benchmark <= {profile.defect_rate_target*100:.2f}%."
                ),
                action=(
                    "Focus first-pass yield improvement at the stage with highest defects and re-simulate."
                ),
            )
        )

    wip_ratio = summary.wip_at_horizon / max(summary.throughput_mean, 1.0)
    if wip_ratio > profile.wip_ratio_target:
        issues.append(
            _BenchmarkIssue(
                priority=2,
                finding=(
                    f"End-of-shift WIP is {wip_ratio:.2f}x of one-shift output, above target <= {profile.wip_ratio_target:.2f}x."
                ),
                action=(
                    "Control release rate to bottleneck capacity and cap queue size at upstream stages."
                ),
            )
        )

    variability = _throughput_variability(summary)
    if variability > 0.35:
        issues.append(
            _BenchmarkIssue(
                priority=3,
                finding=(
                    f"Output variability is high (P90-P10 spread is {variability*100:.1f}% of mean output)."
                ),
                action=(
                    "Add line buffering policy and shift-level sequencing rules to stabilize daily output."
                ),
            )
        )

    if not issues:
        findings = [
            "Current line is within benchmark target bands for capacity loading, queueing, and flow."
        ]
        plan = [
            "Keep current setup and run a stress test with +15% demand and one downtime event to verify robustness."
        ]
        return profile.name, notes, findings, plan

    issues_sorted = sorted(issues, key=lambda i: i.priority)
    findings = [issue.finding for issue in issues_sorted]
    plan = [issue.action for issue in issues_sorted]

    return profile.name, notes, _dedupe_lines(findings), _dedupe_lines(plan)


def _recommendations(summary: SimulationSummary) -> List[str]:
    recs: List[str] = []

    bottleneck = next(
        (s for s in summary.station_metrics if s.name == summary.bottleneck_station),
        None,
    )
    if bottleneck and bottleneck.utilization > 0.9:
        recs.append(
            f"{bottleneck.name} is almost always busy. Add one more machine/person there first."
        )

    long_queue = max(summary.station_metrics, key=lambda s: s.avg_queue_len, default=None)
    if long_queue and long_queue.avg_queue_len > 2:
        recs.append(
            f"{long_queue.name} has a long waiting line (about {long_queue.avg_queue_len:.1f} on average)."
        )

    quality_hotspot = max(summary.station_metrics, key=lambda s: s.defected_jobs, default=None)
    if quality_hotspot and quality_hotspot.defected_jobs > 0:
        recs.append(
            f"Most quality losses happen at {quality_hotspot.name}. Improving quality there gives the fastest gain."
        )

    if summary.wip_at_horizon > summary.throughput_mean * 0.3:
        recs.append(
            "A lot of parts are still in process at shift end. This usually means the line is overloaded at one step."
        )

    if (
        summary.what_if_plus_one_server_uplift_pct is not None
        and summary.what_if_plus_one_server_uplift_pct > 1.0
    ):
        recs.append(
            "Adding one more machine/person at the bottleneck is estimated to raise output by "
            f"{summary.what_if_plus_one_server_uplift_pct:.1f}%."
        )

    if not recs:
        recs.append("Current setup looks balanced. Next step: test a high-demand day and planned downtime.")

    return recs


def _estimate_plus_one_server_uplift(process: ProcessSpec, bottleneck_station: str) -> Optional[Tuple[float, float]]:
    if not bottleneck_station:
        return None

    baseline_runs = max(5, min(12, process.replications))

    trial = process.model_copy(deep=True)
    target = next((s for s in trial.stations if s.name == bottleneck_station), None)
    if target is None:
        return None

    target.servers += 1

    base_tp = statistics.fmean(
        _simulate_once(process, seed=3000 + i).throughput for i in range(baseline_runs)
    )
    new_tp = statistics.fmean(
        _simulate_once(trial, seed=4000 + i).throughput for i in range(baseline_runs)
    )
    if base_tp <= 0:
        return (new_tp, 0.0)

    uplift_pct = ((new_tp - base_tp) / base_tp) * 100.0
    return (new_tp, uplift_pct)


def _select_bottleneck_station(process: ProcessSpec, metrics: List[StationMetrics]) -> str:
    if not metrics:
        return ""

    by_key = {_normalize_station_key(s.name): s for s in process.stations}

    def _effective_cycle_per_job(name: str) -> float:
        station = by_key.get(_normalize_station_key(name))
        if station is None:
            return 1.0
        cycle = station.process_time_min if station.process_time_min is not None else 1.0
        servers = max(1, station.servers)
        return max(0.001, cycle / servers)

    def _score(metric: StationMetrics) -> Tuple[float, float, float, float]:
        eff_cycle = _effective_cycle_per_job(metric.name)
        pressure = metric.utilization * eff_cycle
        return (pressure, metric.utilization, metric.avg_wait_min, eff_cycle)

    return max(metrics, key=_score).name


def run_simulation(process: ProcessSpec) -> SimulationSummary:
    replications = max(1, process.replications)
    horizon = process.horizon_min or 480.0
    sample_interval = 15.0

    runs = [_simulate_once(process, seed=1000 + i) for i in range(replications)]

    throughput_values = [float(r.throughput) for r in runs]
    cycle_values = [r.avg_cycle_time_min for r in runs]
    wip_values = [float(r.wip_at_horizon) for r in runs]

    station_count = len(process.stations)
    aggregated_station_metrics: List[StationMetrics] = []
    for idx in range(station_count):
        name = process.stations[idx].name
        utilizations = [r.station_metrics[idx].utilization for r in runs]
        waits = [r.station_metrics[idx].avg_wait_min for r in runs]
        queues = [r.station_metrics[idx].avg_queue_len for r in runs]
        processed = [r.station_metrics[idx].processed_jobs for r in runs]
        dropped = [r.station_metrics[idx].dropped_jobs for r in runs]
        defected = [r.station_metrics[idx].defected_jobs for r in runs]

        aggregated_station_metrics.append(
            StationMetrics(
                name=name,
                utilization=statistics.fmean(utilizations),
                avg_wait_min=statistics.fmean(waits),
                avg_queue_len=statistics.fmean(queues),
                processed_jobs=int(round(statistics.fmean(processed))),
                dropped_jobs=int(round(statistics.fmean(dropped))),
                defected_jobs=int(round(statistics.fmean(defected))),
            )
        )

    bottleneck_station = _select_bottleneck_station(process, aggregated_station_metrics)

    sampled_per_run = [
        _sample_points_from_snapshots(run.snapshots, horizon=horizon, sample_interval=sample_interval)
        for run in runs
    ]
    aggregated_points: List[SimulationSeriesPoint] = []
    if sampled_per_run:
        point_count = min(len(points) for points in sampled_per_run)
        for idx in range(point_count):
            minute = sampled_per_run[0][idx].minute
            tp_mean = statistics.fmean(p[idx].throughput for p in sampled_per_run)
            wip_mean = statistics.fmean(p[idx].wip for p in sampled_per_run)
            aggregated_points.append(
                SimulationSeriesPoint(minute=minute, throughput=tp_mean, wip=wip_mean)
            )

    summary = SimulationSummary(
        throughput_mean=statistics.fmean(throughput_values),
        throughput_p10=_percentile(throughput_values, 0.10),
        throughput_p90=_percentile(throughput_values, 0.90),
        avg_cycle_time_min=statistics.fmean(cycle_values) if cycle_values else 0.0,
        wip_at_horizon=statistics.fmean(wip_values),
        bottleneck_station=bottleneck_station,
        station_metrics=aggregated_station_metrics,
        recommendations=[],
        time_series=SimulationSeries(
            sample_interval_min=sample_interval,
            points=aggregated_points,
        ),
    )

    uplift = _estimate_plus_one_server_uplift(process, summary.bottleneck_station)
    if uplift is not None:
        summary.what_if_plus_one_server_throughput = uplift[0]
        summary.what_if_plus_one_server_uplift_pct = uplift[1]

    (
        summary.benchmark_profile,
        summary.benchmark_notes,
        summary.benchmark_findings,
        summary.improvement_plan,
    ) = _benchmark_analysis(summary, process)

    summary.recommendations = _dedupe_lines(summary.improvement_plan + _recommendations(summary))

    return summary
