from __future__ import annotations

import re
from typing import List, Optional

from .models import ParseResult, StationPatch


TIME_PATTERN = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\b",
    re.IGNORECASE,
)

CYCLE_TIME_PATTERN = re.compile(
    r"cycle\s*time\s*[:=]?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)?\b",
    re.IGNORECASE,
)

STATION_SERVER_PATTERN = re.compile(
    r"(?P<count>-?\d+)\s*(?:operators?|machines?|workers?|servers?|people|staff)\b",
    re.IGNORECASE,
)

PARALLEL_MACHINE_PATTERN = re.compile(
    r"(?:parallel|prallel)\s*(?:machines?|machine|operators?|workers?|servers?)\s*[:=]?\s*(?P<count>-?\d+)\b",
    re.IGNORECASE,
)

QUEUE_PATTERN = re.compile(
    r"queue(?:\s*(?:size|capacity))?\s*(?:of\s*)?(?P<cap>\d+)\b",
    re.IGNORECASE,
)

QUALITY_RATE_PATTERN = re.compile(
    r"(?:rework|defect|scrap|reject|rejection)(?:\s*rate)?\s*[:=]?\s*(?P<rate>\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)

QUALITY_TRAILING_PATTERN = re.compile(
    r"(?P<rate>\d+(?:\.\d+)?)\s*%\s*(?:rework|defect|defects|scrap|reject|rejection)\b",
    re.IGNORECASE,
)

ARRIVAL_EVERY_PATTERN = re.compile(
    r"(?:arrivals?|arrive|jobs?|parts?|units?|orders?)\D{0,30}?every\s+(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\b",
    re.IGNORECASE,
)

ARRIVAL_RATE_PATTERN = re.compile(
    r"(?P<rate>\d+(?:\.\d+)?)\s*(?:jobs?|parts?|units?|orders?)\s*(?:per|/)\s*(?P<unit>hour|hr|h|minute|min|m)\b",
    re.IGNORECASE,
)

HORIZON_PATTERN_1 = re.compile(
    r"(?:simulate|run|horizon|duration|for)\D{0,20}?(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>hours?|hrs?|hr|h|minutes?|mins?|min|m)\b",
    re.IGNORECASE,
)

HORIZON_PATTERN_2 = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>hours?|hrs?|hr|h|minutes?|mins?|min|m)\s*shift\b",
    re.IGNORECASE,
)

REPLICATION_PATTERN = re.compile(
    r"(?P<count>\d+)\s*(?:replications|replication|runs|simulations)\b",
    re.IGNORECASE,
)

NUMBERED_STAGE_PATTERN = re.compile(
    r"(?P<idx>\d+)\s*[.)]\s*(?P<name>[^()]+?)\s*\((?P<body>[^)]*)\)",
    re.IGNORECASE,
)

GLOBAL_KEYWORDS = {
    "arrival",
    "arrivals",
    "arrive",
    "simulate",
    "simulation",
    "horizon",
    "duration",
    "shift",
    "demand",
    "throughput",
    "wip",
}

NOISE_WORDS = {
    "the",
    "a",
    "an",
    "step",
    "steps",
    "stage",
    "stages",
    "station",
    "process",
    "processing",
    "takes",
    "take",
    "time",
    "with",
    "are",
    "at",
    "for",
    "is",
    "and",
    "include",
    "includes",
    "our",
    "line",
    "flow",
}


def _to_minutes(value: float, unit: str) -> float:
    unit = unit.lower()
    if unit.startswith("s") and unit not in {"shift", "shifts"}:
        return value / 60.0
    if unit.startswith("h"):
        return value * 60.0
    return value


def _extract_process_time_min(chunk: str) -> tuple[Optional[float], Optional[int]]:
    cycle_match = CYCLE_TIME_PATTERN.search(chunk)
    if cycle_match:
        value = float(cycle_match.group("value"))
        unit = cycle_match.group("unit")
        if unit:
            return _to_minutes(value, unit), cycle_match.start()
        return value, cycle_match.start()

    time_match = TIME_PATTERN.search(chunk)
    if time_match:
        value = float(time_match.group("value"))
        unit = time_match.group("unit")
        return _to_minutes(value, unit), time_match.start()

    return None, None


def _extract_servers(chunk: str) -> Optional[int]:
    m = PARALLEL_MACHINE_PATTERN.search(chunk)
    if m:
        return max(1, int(m.group("count")))

    m = STATION_SERVER_PATTERN.search(chunk)
    if m:
        return max(1, int(m.group("count")))

    return None


def _extract_queue_capacity(chunk: str) -> Optional[int]:
    m = QUEUE_PATTERN.search(chunk)
    if not m:
        return None
    return max(1, int(m.group("cap")))


def _extract_quality_rate(chunk: str) -> Optional[float]:
    m = QUALITY_RATE_PATTERN.search(chunk)
    if not m:
        m = QUALITY_TRAILING_PATTERN.search(chunk)
    if not m:
        return None
    rate = float(m.group("rate")) / 100.0
    return max(0.0, min(1.0, rate))


def _clean_station_name(chunk: str, time_start: Optional[int]) -> Optional[str]:
    head = chunk
    if time_start is not None:
        head = chunk[:time_start]

    head = re.sub(r"[.:()\-]", " ", head)
    head = re.sub(r"\b\d+\b", " ", head)
    head = re.sub(r"\s+", " ", head).strip()
    if not head:
        return None

    words = [w for w in head.split() if w.lower() not in NOISE_WORDS]
    if not words:
        return None

    candidate = " ".join(words).strip(" ,.;")
    if not candidate:
        return None

    lower = candidate.lower()
    if any(k in lower for k in GLOBAL_KEYWORDS):
        return None

    return candidate.title()


def _dedupe_station_patches(patches: List[StationPatch]) -> List[StationPatch]:
    deduped: List[StationPatch] = []
    by_name = {}
    for patch in patches:
        key = patch.name.lower().strip()
        if key in by_name:
            existing = by_name[key]
            if patch.process_time_min is not None:
                existing.process_time_min = patch.process_time_min
            if patch.servers is not None:
                existing.servers = patch.servers
            if patch.queue_capacity is not None:
                existing.queue_capacity = patch.queue_capacity
            if patch.defect_rate is not None:
                existing.defect_rate = patch.defect_rate
            continue

        by_name[key] = patch
        deduped.append(patch)

    return deduped


def _extract_numbered_stage_patches(text: str) -> tuple[List[StationPatch], str]:
    patches: List[StationPatch] = []

    for match in NUMBERED_STAGE_PATTERN.finditer(text):
        raw_name = re.sub(r"\s+", " ", match.group("name")).strip(" ,.;:-")
        if not raw_name:
            continue

        # Drop list-prefix text like "process stages include" from the first stage.
        raw_name = re.sub(
            r"^(?:our\s+)?(?:process\s+)?(?:stages?\s+)?(?:include\s+)?",
            "",
            raw_name,
            flags=re.IGNORECASE,
        ).strip()
        if not raw_name:
            continue

        body = match.group("body")
        patch = StationPatch(name=raw_name.title())

        process_time_min, _ = _extract_process_time_min(body)
        if process_time_min is not None:
            patch.process_time_min = process_time_min

        servers = _extract_servers(body)
        if servers is not None:
            patch.servers = servers

        queue_cap = _extract_queue_capacity(body)
        if queue_cap is not None:
            patch.queue_capacity = queue_cap

        quality_rate = _extract_quality_rate(body)
        if quality_rate is not None:
            patch.defect_rate = quality_rate

        patches.append(patch)

    residual = NUMBERED_STAGE_PATTERN.sub(" ", text)
    return patches, residual


def _extract_station_patches(text: str) -> List[StationPatch]:
    numbered_patches, residual_text = _extract_numbered_stage_patches(text)
    patches: List[StationPatch] = list(numbered_patches)

    chunks = [
        c.strip()
        for c in re.split(r"\s*(?:->|=>|then|;|\n|\. )\s*", residual_text)
        if c.strip()
    ]

    for chunk in chunks:
        lower = chunk.lower()
        process_time_min, time_start = _extract_process_time_min(chunk)

        has_station_like_signal = any(
            key in lower
            for key in [
                "cut",
                "weld",
                "paint",
                "pack",
                "assemble",
                "inspect",
                "machine",
                "machin",
                "mold",
            ]
        ) or "->" in text

        if process_time_min is None and not has_station_like_signal:
            continue

        if any(k in lower for k in GLOBAL_KEYWORDS) and not has_station_like_signal:
            continue

        name = _clean_station_name(chunk, time_start)
        if not name:
            continue

        patch = StationPatch(name=name)

        if process_time_min is not None:
            patch.process_time_min = process_time_min

        servers = _extract_servers(chunk)
        if servers is not None:
            patch.servers = servers

        queue_cap = _extract_queue_capacity(chunk)
        if queue_cap is not None:
            patch.queue_capacity = queue_cap

        quality_rate = _extract_quality_rate(chunk)
        if quality_rate is not None:
            patch.defect_rate = quality_rate

        patches.append(patch)

    return _dedupe_station_patches(patches)


def _extract_interarrival(text: str) -> Optional[float]:
    every_match = ARRIVAL_EVERY_PATTERN.search(text)
    if every_match:
        value = float(every_match.group("value"))
        unit = every_match.group("unit")
        return _to_minutes(value, unit)

    rate_match = ARRIVAL_RATE_PATTERN.search(text)
    if rate_match:
        rate = float(rate_match.group("rate"))
        if rate <= 0:
            return None
        unit = rate_match.group("unit").lower()
        if unit.startswith("h"):
            return 60.0 / rate
        return 1.0 / rate

    generic_every = re.search(
        r"every\s+(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\b",
        text,
        re.IGNORECASE,
    )
    if generic_every and re.search(r"arriv|job|part|order|unit", text, re.IGNORECASE):
        return _to_minutes(float(generic_every.group("value")), generic_every.group("unit"))

    return None


def _extract_horizon(text: str) -> Optional[float]:
    m = HORIZON_PATTERN_1.search(text)
    if m:
        return _to_minutes(float(m.group("value")), m.group("unit"))

    m = HORIZON_PATTERN_2.search(text)
    if m:
        return _to_minutes(float(m.group("value")), m.group("unit"))

    return None


def _extract_replications(text: str) -> Optional[int]:
    m = REPLICATION_PATTERN.search(text)
    if not m:
        return None
    return max(1, int(m.group("count")))


def parse_message(text: str) -> ParseResult:
    text = text.strip()
    result = ParseResult()
    if not text:
        result.warnings.append("Message was empty.")
        return result

    result.station_patches = _extract_station_patches(text)
    result.interarrival_min = _extract_interarrival(text)
    result.horizon_min = _extract_horizon(text)
    result.replications = _extract_replications(text)

    return result
