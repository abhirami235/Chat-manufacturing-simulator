from __future__ import annotations

import re
import statistics
from typing import Dict, List, Optional, Tuple

from .models import ChatResponse, ParseResult, ProcessSpec, SessionState, SimulationSummary, StationPatch, StationSpec
from .parser import parse_message
from .simulator import run_simulation


UNKNOWN_REPLY_PATTERN = re.compile(
    r"\b(?:don'?t\s+know|do\s+not\s+know|not\s+sure|unknown|no\s+idea|idk|skip|estimate\s+it)\b",
    re.IGNORECASE,
)

IMPROVEMENT_YES_PATTERN = re.compile(
    r"\b(?:yes|yep|yeah|sure|ok|okay|improve|optimi[sz]e|go ahead|please do|do it)\b",
    re.IGNORECASE,
)

IMPROVEMENT_NO_PATTERN = re.compile(
    r"\b(?:no|nope|not now|later|skip|stop)\b",
    re.IGNORECASE,
)

DEFAULT_CYCLE_TIME_MIN = 10.0
DEFAULT_HORIZON_MIN = 8.0 * 60.0
TARGET_LINE_UTILIZATION = 0.85


class ConversationManager:
    def __init__(self) -> None:
        self._sessions: Dict[str, SessionState] = {}

    def get_or_create_session(self, session_id: str) -> SessionState:
        if session_id not in self._sessions:
            self._sessions[session_id] = SessionState()
        return self._sessions[session_id]

    def _merge_station_patch(self, process: ProcessSpec, patch: StationPatch) -> None:
        key = patch.name.strip().lower()
        existing = next((s for s in process.stations if s.name.strip().lower() == key), None)

        if existing is None:
            existing = StationSpec(name=patch.name)
            process.stations.append(existing)

        if patch.process_time_min is not None:
            existing.process_time_min = patch.process_time_min
        if patch.servers is not None:
            existing.servers = patch.servers
        if patch.queue_capacity is not None:
            existing.queue_capacity = patch.queue_capacity
        if patch.defect_rate is not None:
            existing.defect_rate = patch.defect_rate

    def _merge_parse_result(self, process: ProcessSpec, parsed: ParseResult) -> None:
        for patch in parsed.station_patches:
            self._merge_station_patch(process, patch)

        if parsed.interarrival_min is not None:
            process.interarrival_min = parsed.interarrival_min

        if parsed.horizon_min is not None:
            process.horizon_min = parsed.horizon_min

        if parsed.replications is not None:
            process.replications = parsed.replications

    def _message_indicates_unknown(self, message: str) -> bool:
        return bool(UNKNOWN_REPLY_PATTERN.search(message or ""))

    def _message_confirms_improvement(self, message: str) -> bool:
        return bool(IMPROVEMENT_YES_PATTERN.search(message or ""))

    def _message_declines_improvement(self, message: str) -> bool:
        return bool(IMPROVEMENT_NO_PATTERN.search(message or ""))

    def _estimate_interarrival_min(self, process: ProcessSpec) -> float:
        cycle_times = [s.process_time_min for s in process.stations if s.process_time_min is not None]
        if not cycle_times:
            return 5.0

        bottleneck_time = max(cycle_times)
        estimate = bottleneck_time / TARGET_LINE_UTILIZATION
        return max(0.25, estimate)

    def _apply_defaults_for_missing(self, process: ProcessSpec) -> List[str]:
        assumptions: List[str] = []

        known_times = [s.process_time_min for s in process.stations if s.process_time_min is not None]
        fallback_cycle = statistics.median(known_times) if known_times else DEFAULT_CYCLE_TIME_MIN

        missing_times = [s for s in process.stations if s.process_time_min is None]
        if missing_times:
            for station in missing_times:
                station.process_time_min = fallback_cycle
            names = ", ".join(s.name for s in missing_times)
            assumptions.append(
                f"Estimated missing cycle time for {names} as {fallback_cycle:.1f} minutes each."
            )

        if process.interarrival_min is None:
            process.interarrival_min = self._estimate_interarrival_min(process)
            assumptions.append(
                f"Estimated job arrivals as one every {process.interarrival_min:.1f} minutes."
            )

        if process.horizon_min is None:
            process.horizon_min = DEFAULT_HORIZON_MIN
            assumptions.append("Used a default simulation length of one 8-hour shift.")

        return assumptions

    def _next_followup_question(self, process: ProcessSpec) -> Optional[str]:
        if not process.stations:
            return (
                "Please share your main process steps in order. "
                "Example: Cutting -> Welding -> Paint."
            )

        missing_times = [s.name for s in process.stations if s.process_time_min is None]
        if missing_times:
            names = ", ".join(missing_times)
            return (
                "How long does one part take at each of these steps: "
                f"{names}? If you are not sure, just say 'not sure' and I will estimate."
            )

        if process.interarrival_min is None:
            return (
                "About how often does a new part/order enter your line? "
                "Example: every 2 minutes or 30 per hour. "
                "If not sure, say 'not sure'."
            )

        if process.horizon_min is None:
            return "How long should I simulate (for example one 8-hour shift)? If not sure, say 'not sure'."

        return None

    def _process_snapshot(self, process: ProcessSpec) -> str:
        if not process.stations:
            return "I have not captured any process steps yet."

        parts: List[str] = []
        for s in process.stations:
            time_str = f"{s.process_time_min:.1f} min" if s.process_time_min is not None else "time missing"
            parts.append(f"{s.name} ({time_str}, parallel machines: {s.servers})")

        arrival = (
            f"one new job every {process.interarrival_min:.1f} min"
            if process.interarrival_min is not None
            else "arrival pace missing"
        )
        horizon = (
            f"simulation length {process.horizon_min / 60.0:.1f} hours"
            if process.horizon_min is not None
            else "simulation length missing"
        )

        return f"Captured line: {' -> '.join(parts)} | {arrival} | {horizon}"

    def _build_improved_process(
        self,
        process: ProcessSpec,
        baseline: SimulationSummary,
    ) -> Tuple[ProcessSpec, List[str]]:
        improved = process.model_copy(deep=True)
        changes: List[str] = []

        if improved.stations and baseline.bottleneck_station:
            bottleneck_spec = next(
                (s for s in improved.stations if s.name == baseline.bottleneck_station),
                None,
            )
            if bottleneck_spec is not None:
                before_servers = bottleneck_spec.servers
                bottleneck_spec.servers += 1
                changes.append(
                    f"Added 1 parallel machine/operator at {bottleneck_spec.name} ({before_servers} -> {bottleneck_spec.servers})."
                )

                if bottleneck_spec.process_time_min is not None and bottleneck_spec.process_time_min > 0.2:
                    before_ct = bottleneck_spec.process_time_min
                    bottleneck_spec.process_time_min = max(0.1, bottleneck_spec.process_time_min * 0.90)
                    changes.append(
                        f"Reduced cycle time at {bottleneck_spec.name} by 10% ({before_ct:.1f} -> {bottleneck_spec.process_time_min:.1f} min)."
                    )

        quality_hotspot = max(
            baseline.station_metrics,
            key=lambda m: m.defected_jobs,
            default=None,
        )
        if quality_hotspot is not None and quality_hotspot.defected_jobs > 0:
            quality_spec = next(
                (s for s in improved.stations if s.name == quality_hotspot.name),
                None,
            )
            if quality_spec is not None and quality_spec.defect_rate > 0:
                before_def = quality_spec.defect_rate
                quality_spec.defect_rate = max(0.0, quality_spec.defect_rate * 0.75)
                changes.append(
                    f"Improved quality at {quality_spec.name} (defect/rework {before_def*100:.2f}% -> {quality_spec.defect_rate*100:.2f}%)."
                )

        if not changes and improved.stations:
            fallback = max(improved.stations, key=lambda s: (s.process_time_min or 0.0))
            before_ct = fallback.process_time_min or 1.0
            fallback.process_time_min = max(0.1, before_ct * 0.92)
            changes.append(
                f"Reduced cycle time at {fallback.name} by 8% ({before_ct:.1f} -> {fallback.process_time_min:.1f} min)."
            )

        return improved, changes

    def _baseline_reply_text(
        self,
        process: ProcessSpec,
        summary: SimulationSummary,
        assumptions: List[str],
    ) -> str:
        horizon_hours = (process.horizon_min or DEFAULT_HORIZON_MIN) / 60.0
        assumptions_block = ""
        if assumptions:
            assumptions_block = "\nAssumptions used:\n" + "\n".join([f"- {a}" for a in assumptions])

        reply = (
            "Simulation complete.\n"
            f"For {horizon_hours:.1f} hours: finished units {summary.throughput_mean:.1f} "
            f"(range {summary.throughput_p10:.1f}-{summary.throughput_p90:.1f}), "
            f"average cycle time {summary.avg_cycle_time_min:.1f} min, "
            f"end WIP {summary.wip_at_horizon:.1f}.\n"
            f"Main bottleneck: {summary.bottleneck_station}.\n"
            "A visual simulation chart is shown below (throughput and WIP over time).\n\n"
            "Do you want me to generate an improved process simulation as a comparison? Reply 'yes' or 'no'."
            f"{assumptions_block}"
        )

        return reply

    def _improved_reply_text(
        self,
        process: ProcessSpec,
        baseline: SimulationSummary,
        improved: SimulationSummary,
        changes: List[str],
    ) -> str:
        horizon_hours = (process.horizon_min or DEFAULT_HORIZON_MIN) / 60.0

        tp_delta = improved.throughput_mean - baseline.throughput_mean
        tp_delta_pct = (tp_delta / baseline.throughput_mean * 100.0) if baseline.throughput_mean > 0 else 0.0

        cycle_delta = improved.avg_cycle_time_min - baseline.avg_cycle_time_min
        wip_delta = improved.wip_at_horizon - baseline.wip_at_horizon

        change_lines = "\n".join([f"- {c}" for c in changes]) if changes else "- No structural change applied."

        reply = (
            "Improved simulation complete.\n"
            f"Baseline vs improved for {horizon_hours:.1f} hours:\n"
            f"- Finished units: {baseline.throughput_mean:.1f} -> {improved.throughput_mean:.1f} ({tp_delta:+.1f}, {tp_delta_pct:+.1f}%).\n"
            f"- Average cycle time: {baseline.avg_cycle_time_min:.1f} -> {improved.avg_cycle_time_min:.1f} min ({cycle_delta:+.1f}).\n"
            f"- End WIP: {baseline.wip_at_horizon:.1f} -> {improved.wip_at_horizon:.1f} ({wip_delta:+.1f}).\n\n"
            "Changes applied to create improved process:\n"
            f"{change_lines}\n\n"
            "A visual baseline vs improved simulation chart is shown below."
        )
        return reply

    def handle_chat(self, session_id: str, message: str) -> ChatResponse:
        session = self.get_or_create_session(session_id)
        clean_message = (message or "").strip()
        session.messages.append({"role": "user", "content": clean_message})

        # Handle explicit yes/no response after a simulation was already shown.
        if session.awaiting_improvement_confirmation and self._message_confirms_improvement(clean_message):
            baseline = session.last_simulation or run_simulation(session.process)
            improved_process, changes = self._build_improved_process(session.process, baseline)
            improved = run_simulation(improved_process)
            improved.assumptions_used = list(baseline.assumptions_used)

            reply = self._improved_reply_text(improved_process, baseline, improved, changes)

            session.process = improved_process
            session.last_simulation = improved
            session.awaiting_improvement_confirmation = False
            session.messages.append({"role": "assistant", "content": reply})

            return ChatResponse(
                reply=reply,
                followup_question=None,
                needs_followup=False,
                can_simulate=True,
                awaiting_improvement_confirmation=False,
                extracted_process=session.process,
                simulation=baseline,
                improved_simulation=improved,
                improvement_changes=changes,
            )

        if session.awaiting_improvement_confirmation and self._message_declines_improvement(clean_message):
            session.awaiting_improvement_confirmation = False
            baseline = session.last_simulation
            reply = "No problem. Keeping the current process simulation. Tell me when you want to run an improved comparison."
            session.messages.append({"role": "assistant", "content": reply})

            return ChatResponse(
                reply=reply,
                followup_question=None,
                needs_followup=False,
                can_simulate=baseline is not None,
                awaiting_improvement_confirmation=False,
                extracted_process=session.process,
                simulation=baseline,
                improved_simulation=None,
                improvement_changes=[],
            )

        # If user sends new details instead of yes/no, resume normal parsing flow.
        if session.awaiting_improvement_confirmation:
            session.awaiting_improvement_confirmation = False

        parsed = parse_message(clean_message)
        self._merge_parse_result(session.process, parsed)

        unknown_reply = self._message_indicates_unknown(clean_message)
        assumptions: List[str] = []

        followup = self._next_followup_question(session.process)
        if followup and unknown_reply and session.process.stations:
            assumptions = self._apply_defaults_for_missing(session.process)
            followup = self._next_followup_question(session.process)

        if followup:
            if unknown_reply and not session.process.stations:
                helper_text = (
                    "I can estimate missing numbers, but I still need at least the process step names first.\n\n"
                )
            elif assumptions:
                helper_text = (
                    "I filled in some estimates, but one key input is still missing.\n\n"
                )
            else:
                helper_text = ""

            reply = f"{self._process_snapshot(session.process)}\n\n{helper_text}{followup}"
            session.messages.append({"role": "assistant", "content": reply})
            return ChatResponse(
                reply=reply,
                followup_question=followup,
                needs_followup=True,
                can_simulate=False,
                awaiting_improvement_confirmation=False,
                extracted_process=session.process,
                simulation=None,
                improved_simulation=None,
                improvement_changes=[],
            )

        summary = run_simulation(session.process)
        summary.assumptions_used = assumptions

        reply = self._baseline_reply_text(session.process, summary, assumptions)

        session.last_simulation = summary
        session.awaiting_improvement_confirmation = True
        session.messages.append({"role": "assistant", "content": reply})

        return ChatResponse(
            reply=reply,
            followup_question=None,
            needs_followup=False,
            can_simulate=True,
            awaiting_improvement_confirmation=True,
            extracted_process=session.process,
            simulation=summary,
            improved_simulation=None,
            improvement_changes=[],
        )
