from __future__ import annotations

import re
import statistics
from typing import Dict, List, Optional, Tuple

from .models import (
    ChatResponse,
    ParseResult,
    ProcessSpec,
    ReworkLink,
    SessionState,
    SimulationSummary,
    StationPatch,
    StationSpec,
)
from .parser import parse_arrival_message, parse_fail_rate_message, parse_horizon_message, parse_message
from .simulator import run_simulation


UNKNOWN_REPLY_PATTERN = re.compile(
    r"\b(?:don'?t\s+know|do\s+not\s+know|not\s+sure|unknown|no\s+idea|idk|skip)\b",
    re.IGNORECASE,
)

ESTIMATE_REPLY_PATTERN = re.compile(
    r"\b(?:estimate(?:\s+it)?|use\s+estimate|best\s+guess|use\s+defaults?)\b",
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

RESET_PROCESS_PATTERN = re.compile(
    r"\b(?:new process|different process|another process|start over|from scratch|reset|clear all|new line)\b",
    re.IGNORECASE,
)

PROCESS_STRUCTURE_HINT_PATTERN = re.compile(
    r"(?:->|=>|\bprocess stages?\b|\bstages?\s+include\b|\bthen\b|\bnext\b|\bfinally\b|\bfirst\b|\bsecond\b)",
    re.IGNORECASE,
)

NUMBERED_STAGE_HINT_PATTERN = re.compile(r"(?:^|\s)\d+\s*[.)]\s*[a-z]", re.IGNORECASE)

DIRECT_TIME_REPLY_PATTERN = re.compile(
    r"^\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)?\s*$",
    re.IGNORECASE,
)

DEFAULT_CYCLE_TIME_MIN = 10.0
DEFAULT_HORIZON_MIN = 8.0 * 60.0
TARGET_LINE_UTILIZATION = 0.85

FOLLOWUP_STEP_TIME = "STEP_TIME"
FOLLOWUP_ARRIVAL_RATE = "ARRIVAL_RATE"
FOLLOWUP_FAIL_RATE = "FAIL_RATE"
FOLLOWUP_HORIZON = "HORIZON"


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

    def _merge_rework_link(self, process: ProcessSpec, link: ReworkLink) -> None:
        from_name = link.from_step.strip()
        to_name = link.to_step.strip()
        from_station = self._find_station_by_name(process, from_name)
        to_station = self._find_station_by_name(process, to_name)
        if from_station is not None:
            from_name = from_station.name
        if to_station is not None:
            to_name = to_station.name
        if not from_name or not to_name:
            return

        key = (from_name.lower(), to_name.lower())
        existing = {(r.from_step.strip().lower(), r.to_step.strip().lower()) for r in process.rework_links}
        if key not in existing:
            process.rework_links.append(ReworkLink(from_step=from_name, to_step=to_name))

    def _merge_parse_result(self, process: ProcessSpec, parsed: ParseResult) -> None:
        for patch in parsed.station_patches:
            self._merge_station_patch(process, patch)

        for link in parsed.rework_links:
            self._merge_rework_link(process, link)

        if parsed.interarrival_min is not None:
            process.interarrival_min = parsed.interarrival_min

        if parsed.horizon_min is not None:
            process.horizon_min = parsed.horizon_min

        if parsed.replications is not None:
            process.replications = parsed.replications

    def reset_process_model(self, session: SessionState) -> None:
        # Reset current model state so a new process description does not
        # carry forward old stations/config/metrics from prior runs.
        session.process = ProcessSpec()
        session.last_simulation = None
        session.awaiting_improvement_confirmation = False
        session.pending_state = None
        session.pending_step_name = None
        session.pending_quality_step = None

    def _looks_like_process_definition(self, message: str, parsed: ParseResult) -> bool:
        if not parsed.station_patches:
            return False

        station_count = len(parsed.station_patches)
        has_timed_step = any(p.process_time_min is not None for p in parsed.station_patches)
        has_structure_hint = bool(PROCESS_STRUCTURE_HINT_PATTERN.search(message or ""))
        has_numbered_hint = bool(NUMBERED_STAGE_HINT_PATTERN.search(message or ""))

        if station_count >= 3:
            return True
        if station_count >= 2 and (has_timed_step or has_structure_hint or has_numbered_hint):
            return True
        return False

    def _should_reset_for_new_process(
        self,
        session: SessionState,
        message: str,
        parsed: ParseResult,
        expected_input: Optional[str],
    ) -> bool:
        if not session.process.stations:
            return False

        if RESET_PROCESS_PATTERN.search(message or ""):
            return True

        if not self._looks_like_process_definition(message, parsed):
            return False

        # Once a process is complete, any fresh process-definition message starts a new run.
        if expected_input is None:
            return True

        # If we are currently asking for arrival/horizon and user sends a full process
        # description, treat it as the start of a new run.
        if expected_input in {FOLLOWUP_ARRIVAL_RATE, FOLLOWUP_HORIZON, FOLLOWUP_FAIL_RATE}:
            return True

        # If we are asking for times, reset only when new steps are mostly disjoint.
        if expected_input == FOLLOWUP_STEP_TIME:
            existing = {s.name.strip().lower() for s in session.process.stations}
            incoming = {s.name.strip().lower() for s in parsed.station_patches}
            overlap = existing.intersection(incoming)
            return len(overlap) < len(incoming)

        return False

    def _message_indicates_unknown(self, message: str) -> bool:
        return bool(UNKNOWN_REPLY_PATTERN.search(message or ""))

    def _message_requests_estimate(self, message: str) -> bool:
        return bool(ESTIMATE_REPLY_PATTERN.search(message or ""))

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

        fail_source = self._next_missing_fail_rate_source(process)
        if fail_source is not None:
            station = self._find_station_by_name(process, fail_source)
            if station is not None:
                station.defect_rate = 0.05
                assumptions.append(
                    f"Estimated fail/rework rate at {station.name} as 5.0%."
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

    def _find_station_by_name(self, process: ProcessSpec, name: str) -> Optional[StationSpec]:
        key = name.strip().lower()
        if not key:
            return None

        for station in process.stations:
            if station.name.strip().lower() == key:
                return station

        for station in process.stations:
            station_key = station.name.strip().lower()
            if key in station_key or station_key in key:
                return station

        return None

    def _next_missing_fail_rate_source(self, process: ProcessSpec) -> Optional[str]:
        for link in process.rework_links:
            station = self._find_station_by_name(process, link.from_step)
            if station is None:
                continue
            if station.defect_rate <= 0:
                return station.name
        return None

    def _next_followup(self, process: ProcessSpec) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        if not process.stations:
            return (
                None,
                "Please share your main process steps in order. Example: Cutting -> Welding -> Paint.",
                None,
            )

        missing_times = [s.name for s in process.stations if s.process_time_min is None]
        if missing_times:
            step_name = missing_times[0]
            return (
                FOLLOWUP_STEP_TIME,
                f"How long does {step_name} take? Example: 1 minute. If you want me to estimate, reply 'estimate'.",
                step_name,
            )

        fail_source = self._next_missing_fail_rate_source(process)
        if fail_source is not None:
            return (
                FOLLOWUP_FAIL_RATE,
                f"What is the fail/rework rate at {fail_source}? Example: 5%. If you want me to estimate, reply 'estimate'.",
                fail_source,
            )

        if process.interarrival_min is None:
            return (
                FOLLOWUP_ARRIVAL_RATE,
                "About how often does a new part/order enter your line? Example: every 2 minutes or 30 per hour. If you want me to estimate, reply 'estimate'.",
                None,
            )

        if process.horizon_min is None:
            return (
                FOLLOWUP_HORIZON,
                "How long should I simulate (for example one 8-hour shift)? If you want me to estimate, reply 'estimate'.",
                None,
            )

        return (None, None, None)

    def _to_minutes(self, value: float, unit: Optional[str]) -> float:
        if not unit:
            return value
        lower = unit.lower()
        if lower.startswith("s"):
            return value / 60.0
        if lower.startswith("h"):
            return value * 60.0
        return value

    def _extract_direct_time_reply_min(self, message: str) -> Optional[float]:
        text = (message or "").strip()
        if not text:
            return None

        # Keep arrival-rate style replies out of time updates.
        if re.search(r"\b(?:every|per|/)\b", text, re.IGNORECASE):
            return None

        match = DIRECT_TIME_REPLY_PATTERN.match(text)
        if not match:
            return None

        value = float(match.group("value"))
        if value < 0:
            return None
        return self._to_minutes(value, match.group("unit"))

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

        rework = ""
        if process.rework_links:
            loop_links = []
            scrap_links = []
            for link in process.rework_links:
                if re.search(r"\b(?:scrap|reject|discard|removed?)\b", link.to_step, re.IGNORECASE):
                    scrap_links.append(f"{link.from_step} -> Scrap Exit")
                else:
                    loop_links.append(f"{link.from_step} -> {link.to_step}")
            parts_text = []
            if loop_links:
                parts_text.append(f"rework loops: {', '.join(loop_links)}")
            if scrap_links:
                parts_text.append(f"scrap branches: {', '.join(scrap_links)}")
            if parts_text:
                rework = " | " + " | ".join(parts_text)

        return f"Captured line: {' -> '.join(parts)} | {arrival} | {horizon}{rework}"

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

        top_actions = summary.improvement_plan[:3] if summary.improvement_plan else summary.recommendations[:3]
        actions_block = ""
        if top_actions:
            actions_block = "\n\nTop ways to improve this process:\n" + "\n".join([f"- {a}" for a in top_actions])

        reply = (
            "Simulation complete.\n"
            f"For {horizon_hours:.1f} hours: finished units {summary.throughput_mean:.1f} "
            f"(range {summary.throughput_p10:.1f}-{summary.throughput_p90:.1f}), "
            f"average cycle time {summary.avg_cycle_time_min:.1f} min, "
            f"end WIP {summary.wip_at_horizon:.1f}.\n"
            f"Main bottleneck: {summary.bottleneck_station}.\n"
            "A visual simulation chart and process diagram are shown below.\n"
            f"{actions_block}\n\n"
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

        expected_input = session.pending_state
        parsed = ParseResult()
        direct_time_reply_min: Optional[float] = None
        fail_rate_reply: Optional[float] = None

        full_parsed = parse_message(clean_message)
        if self._should_reset_for_new_process(session, clean_message, full_parsed, expected_input):
            self.reset_process_model(session)
            parsed = full_parsed
        elif expected_input == FOLLOWUP_ARRIVAL_RATE and not RESET_PROCESS_PATTERN.search(clean_message):
            # In ARRIVAL_RATE state, parse only arrival text so replies like
            # "every 1 minute" never run station extraction.
            parsed = parse_arrival_message(clean_message)
        elif expected_input == FOLLOWUP_STEP_TIME and not RESET_PROCESS_PATTERN.search(clean_message):
            parsed = ParseResult()
            direct_time_reply_min = self._extract_direct_time_reply_min(clean_message)
        elif expected_input == FOLLOWUP_FAIL_RATE and not RESET_PROCESS_PATTERN.search(clean_message):
            parsed = ParseResult()
            fail_rate_reply = parse_fail_rate_message(clean_message)
        elif expected_input == FOLLOWUP_HORIZON and not RESET_PROCESS_PATTERN.search(clean_message):
            parsed = parse_horizon_message(clean_message)
        else:
            parsed = full_parsed

        self._merge_parse_result(session.process, parsed)

        if expected_input == FOLLOWUP_STEP_TIME and direct_time_reply_min is not None:
            target_name = session.pending_step_name
            target = self._find_station_by_name(session.process, target_name or "")
            if target is not None:
                target.process_time_min = direct_time_reply_min
            else:
                missing_specs = [s for s in session.process.stations if s.process_time_min is None]
                if missing_specs:
                    missing_specs[0].process_time_min = direct_time_reply_min

        if expected_input == FOLLOWUP_FAIL_RATE and fail_rate_reply is not None:
            target_name = session.pending_quality_step
            target = self._find_station_by_name(session.process, target_name or "")
            if target is not None:
                target.defect_rate = fail_rate_reply
            else:
                # Fallback: apply to first unresolved rework source.
                source_name = self._next_missing_fail_rate_source(session.process)
                source_station = self._find_station_by_name(session.process, source_name or "")
                if source_station is not None:
                    source_station.defect_rate = fail_rate_reply

        unknown_reply = self._message_indicates_unknown(clean_message)
        estimate_reply = self._message_requests_estimate(clean_message)
        assumptions: List[str] = []

        next_state, followup, next_target = self._next_followup(session.process)
        if followup and estimate_reply and session.process.stations:
            assumptions = self._apply_defaults_for_missing(session.process)
            next_state, followup, next_target = self._next_followup(session.process)

        if followup:
            session.pending_state = next_state
            session.pending_step_name = next_target if next_state == FOLLOWUP_STEP_TIME else None
            session.pending_quality_step = next_target if next_state == FOLLOWUP_FAIL_RATE else None

            if unknown_reply and not session.process.stations:
                helper_text = (
                    "I can estimate missing numbers, but I still need at least the process step names first.\n\n"
                )
            elif unknown_reply and session.process.stations and not estimate_reply:
                helper_text = (
                    "No problem. If you want me to continue with estimated values, reply 'estimate'.\n\n"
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

        session.pending_state = None
        session.pending_step_name = None
        session.pending_quality_step = None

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
