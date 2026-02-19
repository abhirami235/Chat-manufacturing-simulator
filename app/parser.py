from __future__ import annotations

import re
from typing import Dict, List, Optional

from .models import (
    ParseResult,
    ProcessDecision,
    ProcessEdge,
    ProcessGraph,
    ProcessGraphConfig,
    ReworkLink,
    StationPatch,
)


NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
COUNT_TOKEN_PATTERN = r"-?\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten"


TIME_PATTERN = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\b",
    re.IGNORECASE,
)

CYCLE_TIME_PATTERN = re.compile(
    r"cycle\s*time\s*[:=]?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)?\b",
    re.IGNORECASE,
)

STATION_SERVER_PATTERN = re.compile(
    rf"(?:only\s+)?(?P<count>{COUNT_TOKEN_PATTERN})\s*(?:[a-z][a-z0-9/-]*\s+){{0,3}}(?:operators?|machines?|workers?|servers?|stations?|people|staff)\b",
    re.IGNORECASE,
)

PARALLEL_MACHINE_PATTERN = re.compile(
    rf"(?:parallel|prallel)\s*(?:machines?|machine|operators?|workers?|servers?|stations?|station)\s*[:=]?\s*(?:only\s+)?(?P<count>{COUNT_TOKEN_PATTERN})\b",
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

FAIL_RATE_PATTERN = re.compile(
    r"(?:fail(?:ure)?\s*rate|failure\s*rate)\s*[:=]?\s*(?P<rate>\d+(?:\.\d+)?)\s*%|\b(?P<rate2>\d+(?:\.\d+)?)\s*%\s*(?:fail(?:s|ed|ure)?|failed)\b",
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

ARRIVAL_STANDALONE_EVERY_PATTERN = re.compile(
    r"^\s*every\s+(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\s*$",
    re.IGNORECASE,
)

ARRIVAL_STANDALONE_RATE_PATTERN = re.compile(
    r"^\s*(?P<rate>\d+(?:\.\d+)?)\s*(?:per|/)\s*(?P<unit>hour|hr|h|minute|min|m)\s*$",
    re.IGNORECASE,
)

ARRIVAL_EVERY_RELAXED_PATTERN = re.compile(
    r"(?:^|\b)(?:every\s+)?(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|sec|s|minutes?|mins?|min|m|hours?|hrs?|hr|h)\b",
    re.IGNORECASE,
)

ARRIVAL_RATE_RELAXED_PATTERN = re.compile(
    r"(?:^|\b)(?P<rate>\d+(?:\.\d+)?)\s*(?:per|/)\s*(?P<unit>hour|hr|h|minute|min|m)\b",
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

SENTENCE_SPLIT_PATTERN = re.compile(r"[\n]+|(?<=[.!?;])\s+")
ARROW_SPLIT_PATTERN = re.compile(r"\s*(?:->|=>| then )\s*", re.IGNORECASE)

TIME_ONLY_PATTERN = re.compile(
    r"^\s*(?:it|this|that)\b|\b(?:it|this|that)\s+takes?\b|^\s*takes?\b|^\s*(?:about|around)\b",
    re.IGNORECASE,
)

NAMED_TIME_ONLY_PATTERN = re.compile(
    r"^\s*(?:the\s+)?(?P<name>[a-z][a-z0-9 &/\-]{0,64})\s+takes?\b",
    re.IGNORECASE,
)

RESOURCE_HINT_PATTERN = re.compile(
    r"\b(?:with|using|uses?|has|have|needs?|requires?|staffed|machines?|operators?|workers?|servers?|stations?|staff|working\s+in\s+parallel|parallel|we\s+have|there\s+is|there\s+are|only\s+(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten))\b",
    re.IGNORECASE,
)

RESOURCE_INTRO_PATTERN = re.compile(
    r"^\s*(?:we\s+have|there\s+is|there\s+are|with|using|only\s+(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)|\d+\s*(?:operators?|machines?|workers?|servers?|stations?|people|staff)\b)",
    re.IGNORECASE,
)

RESOURCE_TARGET_PATTERN = re.compile(
    rf"(?:there\s+(?:is|are)\s+|we\s+have\s+)?(?:only\s+)?(?:{COUNT_TOKEN_PATTERN})\s+(?P<name>[a-z][a-z0-9 &/\-]{{0,48}}?)\s+(?:operators?|machines?|workers?|servers?|stations?|people|staff)\b",
    re.IGNORECASE,
)

CONNECTOR_ONLY_PATTERN = re.compile(
    r"^\s*(?:and|then|and then|next|next step|after that|afterwards|following that|followed by|subsequently|finally|lastly|in the end|at the end)\s*$",
    re.IGNORECASE,
)

CONNECTOR_PREFIX_PATTERN = re.compile(
    r"^\s*(?:after|then|finally|next)\b",
    re.IGNORECASE,
)

ROUTING_CONNECTOR_PATTERN = re.compile(
    r"\b(?:go(?:es)?\s+to|move(?:s)?\s+to|proceed(?:s)?\s+to|route(?:s|d)?\s+to|followed\s+by)\b",
    re.IGNORECASE,
)

RULE_HINT_PATTERN = re.compile(
    r"\b(?:fail(?:s|ed|ure)?|scrap(?:ped)?|removed?|rework|go(?:es)?\s+back|send\s+back|return(?:s|ed)?\s+to)\b",
    re.IGNORECASE,
)

DECISION_PREFIX_PATTERN = re.compile(
    r"^\s*(?:if|when|whenever|sometimes)\b",
    re.IGNORECASE,
)

LEADING_CONNECTOR_PATTERN = re.compile(
    r"^\s*(?:finally|then|next|after(?:\s+that)?|afterwards|lastly|in\s+the\s+end|at\s+the\s+end)\b[\s,:-]*",
    re.IGNORECASE,
)

ROUTING_DEST_PATTERN = re.compile(
    r"\b(?:go(?:es)?|move(?:s)?|proceed(?:s)?|route(?:s|d)?|flow(?:s|ed)?|send(?:s|ing)?)\s+to\s+(?P<dest>[a-z][a-z0-9 &/\-]+)",
    re.IGNORECASE,
)

TRAILING_CLAUSE_PATTERN = re.compile(
    r"\b(?:which|that|where)\b.*$",
    re.IGNORECASE,
)

LEADING_ROLE_VERB_PATTERN = re.compile(
    r"^\s*(?:the\s+)?(?:operator|worker|machine|line|station|team|person)\s+(?:does?|do|performs?|handles?)\s+",
    re.IGNORECASE,
)

CONFIG_PHRASE_PATTERN = re.compile(
    r"\b(?:we\s+run|per\s+shift|hours?\s+a\s+day|for\s+\d+(?:\.\d+)?\s*hours?)\b",
    re.IGNORECASE,
)

CONFIG_HINT_PATTERN = re.compile(
    r"\b(?:simulate|simulation|horizon|duration|shift|run\s+(?:the\s+)?line)\b",
    re.IGNORECASE,
)

INTRO_HINT_PATTERN = re.compile(
    r"^\s*(?:we|our)\b.*\b(?:process|production|factory|line)\b",
    re.IGNORECASE,
)

REWORK_PATTERN = re.compile(
    r"(?:fails?|failed|failure|reject(?:ed|ion)?|defect(?:ive)?)\s+(?P<from>[a-z][a-z0-9 &/\-]{1,60})[^.]{0,120}?(?:back to|to)\s+(?P<to>[a-z][a-z0-9 &/\-]{1,60})",
    re.IGNORECASE,
)

REWORK_PATTERN_ALT = re.compile(
    r"(?P<from>[a-z][a-z0-9 &/\-]{1,60})[^.]{0,120}?(?:go(?:es)?|return(?:s)?)\s+back\s+to\s+(?P<to>[a-z][a-z0-9 &/\-]{1,60})",
    re.IGNORECASE,
)

SCRAP_DECISION_PATTERN = re.compile(
    r"(?:if|when|whenever|sometimes)?[^.]{0,100}?"
    r"(?:fail(?:s|ed|ure)?\s+(?P<from_a>[a-z][a-z0-9 &/\-]{1,60})|(?P<from_b>[a-z][a-z0-9 &/\-]{1,60})\s+fail(?:s|ed|ure)?)"
    r"[^.]{0,120}?\b(?:scrap(?:ped)?|discard(?:ed)?|reject(?:ed)?|removed?)\b",
    re.IGNORECASE,
)

EXIT_STEP_PATTERN = re.compile(r"\b(?:scrap|reject|discard|removed?)\b", re.IGNORECASE)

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
    "include",
    "includes",
    "our",
    "line",
    "flow",
    "it",
    "this",
    "that",
    "about",
    "around",
    "we",
    "run",
}

STEP_KEYWORDS = {
    "cut",
    "insert",
    "inserts",
    "insertion",
    "pcb",
    "board",
    "weld",
    "paint",
    "pack",
    "fill",
    "filling",
    "rinse",
    "rinsing",
    "label",
    "labeling",
    "assemble",
    "assembly",
    "inspect",
    "inspection",
    "machining",
    "mold",
    "insertion",
    "solder",
    "soldering",
    "wiring",
    "test",
    "testing",
    "package",
    "packaging",
    "heat",
    "treatment",
    "finish",
    "finishing",
}

ACTION_HINT_PATTERN = re.compile(
    r"\b(?:insert(?:s|ion)?|solder(?:ing)?|wire|wiring|test(?:ing)?|packag(?:e|ing)|drill(?:ing)?|debur(?:r|ring)|cut(?:ting)?|inspect(?:ion|ing)?|machining|paint(?:ing)?|rinse|rinsing|fill(?:ing)?)\b",
    re.IGNORECASE,
)

CLASS_STEP_ACTION = "STEP_ACTION"
CLASS_TIME_ONLY = "TIME_ONLY"
CLASS_RESOURCE_ONLY = "RESOURCE_ONLY"
CLASS_CONNECTOR = "CONNECTOR"
CLASS_DECISION = "DECISION"
CLASS_CONFIG = "CONFIG"
CLASS_OTHER = "OTHER"

SIMILARITY_STOP_WORDS = {
    "the",
    "and",
    "to",
    "for",
    "of",
    "in",
    "a",
    "an",
    "step",
    "steps",
    "stage",
    "stages",
    "station",
    "stations",
    "machine",
    "machines",
    "operator",
    "operators",
    "worker",
    "workers",
    "server",
    "servers",
    "line",
    "process",
}


def _to_minutes(value: float, unit: str) -> float:
    unit = unit.lower()
    if unit.startswith("s") and unit not in {"shift", "shifts"}:
        return value / 60.0
    if unit.startswith("h"):
        return value * 60.0
    return value


def _parse_count(value: str) -> Optional[int]:
    raw = value.strip().lower()
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return NUMBER_WORDS.get(raw)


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
        count = _parse_count(m.group("count"))
        if count is not None:
            return max(1, count)

    m = STATION_SERVER_PATTERN.search(chunk)
    if m:
        count = _parse_count(m.group("count"))
        if count is not None:
            return max(1, count)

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
        m = FAIL_RATE_PATTERN.search(chunk)
    if not m:
        return None
    rate_str = m.groupdict().get("rate") or m.groupdict().get("rate2")
    if rate_str is None:
        return None
    rate = float(rate_str) / 100.0
    return max(0.0, min(1.0, rate))


def _normalize_step_name(name: str) -> Optional[str]:
    name = re.sub(r"\s+", " ", name).strip(" ,.;:-")
    if not name:
        return None

    name = LEADING_CONNECTOR_PATTERN.sub("", name).strip(" ,.;:-")
    name = LEADING_ROLE_VERB_PATTERN.sub("", name).strip(" ,.;:-")
    route_match = ROUTING_DEST_PATTERN.search(name)
    if route_match:
        name = route_match.group("dest")

    name = TRAILING_CLAUSE_PATTERN.sub("", name).strip(" ,.;:-")
    name = re.sub(r"\b(and|then)\s+go(?:es)?\s+back.*$", "", name, flags=re.IGNORECASE).strip(" ,.;:-")
    name = re.sub(r"\s+", " ", name).strip(" ,.;:-")
    if not name:
        return None

    lower = name.lower()

    if ("insert" in lower or "insertion" in lower) and ("circuit board" in lower or "pcb" in lower or "board" in lower):
        return "PCB Insertion"

    if "solder" in lower and "wiring" in lower:
        return "Soldering & Wiring"

    if re.search(r"\btesting?\b", lower):
        return "Testing"

    if re.search(r"\bpackag(?:e|ing)\b", lower):
        return "Packaging"

    if lower.startswith("we run"):
        return None

    tokens = lower.split()
    if tokens and tokens[0] in {"it", "this", "that"}:
        return None

    if lower in {"it about", "this around", "we run", "go to"}:
        return None

    words = []
    for w in name.split():
        wl = w.lower()
        if wl == "pcb":
            words.append("PCB")
        elif wl == "and":
            words.append("&")
        else:
            words.append(w.capitalize())

    normalized = " ".join(words)
    normalized = re.sub(r"\s*&\s*", " & ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized or None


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

    return _normalize_step_name(candidate)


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


def _dedupe_rework_links(links: List[ReworkLink]) -> List[ReworkLink]:
    deduped: List[ReworkLink] = []
    seen = set()
    for link in links:
        key = (link.from_step.lower().strip(), link.to_step.lower().strip())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(link)
    return deduped


def _is_virtual_exit_step(name: Optional[str]) -> bool:
    if not name:
        return False
    return bool(EXIT_STEP_PATTERN.search(name))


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

        name = _normalize_step_name(raw_name)
        if not name:
            continue

        body = match.group("body")
        patch = StationPatch(name=name)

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

    standalone_every = ARRIVAL_STANDALONE_EVERY_PATTERN.match(text.strip())
    if standalone_every:
        return _to_minutes(float(standalone_every.group("value")), standalone_every.group("unit"))

    standalone_rate = ARRIVAL_STANDALONE_RATE_PATTERN.match(text.strip())
    if standalone_rate:
        rate = float(standalone_rate.group("rate"))
        if rate <= 0:
            return None
        unit = standalone_rate.group("unit").lower()
        if unit.startswith("h"):
            return 60.0 / rate
        return 1.0 / rate

    return None


def _extract_interarrival_relaxed(text: str) -> Optional[float]:
    strict = _extract_interarrival(text)
    if strict is not None:
        return strict

    every_match = ARRIVAL_EVERY_RELAXED_PATTERN.search(text)
    if every_match:
        value = float(every_match.group("value"))
        unit = every_match.group("unit")
        return _to_minutes(value, unit)

    rate_match = ARRIVAL_RATE_RELAXED_PATTERN.search(text)
    if rate_match:
        rate = float(rate_match.group("rate"))
        if rate <= 0:
            return None
        unit = rate_match.group("unit").lower()
        if unit.startswith("h"):
            return 60.0 / rate
        return 1.0 / rate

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


def _split_sentences(text: str) -> List[str]:
    sentences = [s.strip() for s in SENTENCE_SPLIT_PATTERN.split(text) if s.strip()]
    return sentences


def _iter_segments(text: str) -> List[str]:
    segments: List[str] = []
    for sentence in _split_sentences(text):
        parts = [p.strip() for p in ARROW_SPLIT_PATTERN.split(sentence) if p.strip()]
        if parts:
            segments.extend(parts)
    return segments


def _looks_like_config_sentence(sentence: str) -> bool:
    lower = sentence.lower()

    if CONFIG_PHRASE_PATTERN.search(sentence):
        return True

    if _extract_interarrival(sentence) is not None:
        return True

    if _extract_horizon(sentence) is not None:
        return True

    if REPLICATION_PATTERN.search(sentence):
        return True

    if CONFIG_HINT_PATTERN.search(lower) and TIME_PATTERN.search(sentence):
        return True

    return False


def _looks_like_rule_sentence(sentence: str) -> bool:
    return bool(RULE_HINT_PATTERN.search(sentence))


def _looks_like_decision_sentence(sentence: str) -> bool:
    if not DECISION_PREFIX_PATTERN.search(sentence):
        return False
    return bool(RULE_HINT_PATTERN.search(sentence) or ROUTING_CONNECTOR_PATTERN.search(sentence))


def _looks_like_time_only_sentence(sentence: str) -> bool:
    if _extract_process_time_min(sentence)[0] is None:
        return False
    return bool(TIME_ONLY_PATTERN.search(sentence))


def _looks_like_named_time_only_sentence(sentence: str) -> bool:
    if _extract_process_time_min(sentence)[0] is None:
        return False
    return bool(NAMED_TIME_ONLY_PATTERN.search(sentence))


def _has_operation_signal(sentence: str) -> bool:
    lower = sentence.lower()
    if ACTION_HINT_PATTERN.search(sentence):
        return True
    return any(k in lower for k in STEP_KEYWORDS)


def _looks_like_resource_sentence(sentence: str) -> bool:
    if _looks_like_config_sentence(sentence):
        return False

    if _looks_like_rule_sentence(sentence):
        return False

    has_time = _extract_process_time_min(sentence)[0] is not None
    has_servers = _extract_servers(sentence) is not None
    has_operation = _has_operation_signal(sentence)
    lower = sentence.lower().strip()
    mentions_resource_noun = bool(
        re.search(r"\b(?:operators?|machines?|workers?|servers?|stations?|people|staff)\b", lower)
    )

    # Sentences explicitly framed as capacity/resource declarations should be
    # attached to the nearest step, even when they mention an operation noun
    # (for example "we have 2 filling machines working in parallel").
    if has_servers and not has_time:
        if RESOURCE_INTRO_PATTERN.search(sentence):
            return True
        if "working in parallel" in lower:
            return True
    if not has_time and mentions_resource_noun and RESOURCE_INTRO_PATTERN.search(sentence):
        return True

    # Keep operation sentences as steps unless they are clearly resource-only.
    if has_operation and not has_servers:
        return False

    if has_time:
        return False

    if RESOURCE_HINT_PATTERN.search(sentence):
        if not has_operation or has_servers:
            return True

    if has_servers:
        return True

    if re.match(r"^\s*\d+\s*(?:operators?|machines?|workers?|servers?|stations?|people|staff)\b", lower):
        return True

    return False


def _looks_like_connector_sentence(sentence: str) -> bool:
    stripped = sentence.strip(" ,.;:-").lower()
    if not stripped:
        return False

    if _looks_like_rule_sentence(sentence):
        return False

    if _looks_like_config_sentence(sentence):
        return False

    # Action-bearing connector sentences (for example "then do soldering")
    # should produce/target stations, not be dropped as pure connectors.
    if _has_operation_signal(sentence):
        return False

    if CONNECTOR_ONLY_PATTERN.match(stripped):
        return True

    has_prefix = bool(CONNECTOR_PREFIX_PATTERN.search(sentence))
    has_routing = bool(ROUTING_CONNECTOR_PATTERN.search(sentence))
    if not has_prefix and not has_routing:
        return False

    if _extract_process_time_min(sentence)[0] is not None:
        return False
    if _extract_servers(sentence) is not None:
        return False
    if _extract_queue_capacity(sentence) is not None:
        return False
    if _extract_quality_rate(sentence) is not None:
        return False

    return True


def _looks_like_step_sentence(sentence: str) -> bool:
    lower = sentence.lower().strip()

    if not lower:
        return False

    if _looks_like_config_sentence(sentence):
        return False

    if _looks_like_time_only_sentence(sentence):
        return False

    if _looks_like_resource_sentence(sentence):
        return False

    if _looks_like_connector_sentence(sentence):
        return False

    if _looks_like_rule_sentence(sentence):
        return False

    if INTRO_HINT_PATTERN.search(lower) and _extract_process_time_min(sentence)[0] is None:
        return False

    if (
        _extract_process_time_min(sentence)[0] is None
        and lower.startswith("we ")
        and "assemble" in lower
        and not any(k in lower for k in {"pcb", "board", "solder", "test", "packag", "inspect"})
    ):
        return False

    # Sentence has a duration but not config/time-only -> likely a real process step.
    if _extract_process_time_min(sentence)[0] is not None:
        return True

    if _has_operation_signal(sentence):
        return True

    return False


def _classify_sentence(sentence: str) -> str:
    if _looks_like_config_sentence(sentence):
        return CLASS_CONFIG

    if _looks_like_decision_sentence(sentence):
        return CLASS_DECISION

    if _looks_like_rule_sentence(sentence):
        return CLASS_DECISION

    if _looks_like_time_only_sentence(sentence):
        return CLASS_TIME_ONLY

    if _looks_like_resource_sentence(sentence):
        return CLASS_RESOURCE_ONLY

    if _looks_like_connector_sentence(sentence):
        return CLASS_CONNECTOR

    if _looks_like_step_sentence(sentence):
        return CLASS_STEP_ACTION

    return CLASS_OTHER


def _apply_resource_fields(
    patch: StationPatch,
    sentence: str,
    *,
    only_if_missing: bool = False,
) -> None:
    servers = _extract_servers(sentence)
    if servers is not None and (not only_if_missing or patch.servers is None):
        patch.servers = servers

    queue_cap = _extract_queue_capacity(sentence)
    if queue_cap is not None and (not only_if_missing or patch.queue_capacity is None):
        patch.queue_capacity = queue_cap

    quality_rate = _extract_quality_rate(sentence)
    if quality_rate is not None and (not only_if_missing or patch.defect_rate is None):
        patch.defect_rate = quality_rate


def _apply_resource_patch(
    target: StationPatch,
    source: StationPatch,
    *,
    only_if_missing: bool = False,
) -> None:
    if source.servers is not None and (not only_if_missing or target.servers is None):
        target.servers = source.servers
    if source.queue_capacity is not None and (not only_if_missing or target.queue_capacity is None):
        target.queue_capacity = source.queue_capacity
    if source.defect_rate is not None and (not only_if_missing or target.defect_rate is None):
        target.defect_rate = source.defect_rate


def _has_resource_fields(patch: StationPatch) -> bool:
    return patch.servers is not None or patch.queue_capacity is not None or patch.defect_rate is not None


def _similarity_tokens(name: str) -> set[str]:
    tokens: set[str] = set()
    for raw in re.findall(r"[a-z0-9]+", (name or "").lower()):
        token = raw.strip()
        if not token or token in SIMILARITY_STOP_WORDS:
            continue
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("es") and len(token) > 4:
            token = token[:-2]
        elif token.endswith("s") and len(token) > 3:
            token = token[:-1]
        if token and token not in SIMILARITY_STOP_WORDS:
            tokens.add(token)
    return tokens


def _step_names_semantically_similar(left: str, right: str) -> bool:
    l = re.sub(r"\s+", " ", (left or "").strip().lower())
    r = re.sub(r"\s+", " ", (right or "").strip().lower())
    if not l or not r:
        return False
    if l == r:
        return True
    if l in r or r in l:
        return True

    lt = _similarity_tokens(l)
    rt = _similarity_tokens(r)
    if not lt or not rt:
        return False
    if lt.issubset(rt) or rt.issubset(lt):
        return True

    overlap = len(lt.intersection(rt))
    return overlap > 0 and overlap / max(1, min(len(lt), len(rt))) >= 0.8


def _looks_like_equipment_label(name: str) -> bool:
    return bool(re.search(r"\b(?:machine|machines|station|stations|line|cell|workstation)\b", name, re.IGNORECASE))


def _choose_merged_step_name(timed: StationPatch, untimed: StationPatch) -> str:
    timed_name = timed.name
    untimed_name = untimed.name

    # If untimed label is an equipment phrase ("coffee filling machine"),
    # prefer the concise timed action label ("filling").
    if _looks_like_equipment_label(untimed_name) and not _looks_like_equipment_label(timed_name):
        return timed_name

    timed_tokens = _similarity_tokens(timed_name)
    untimed_tokens = _similarity_tokens(untimed_name)

    # If timed label is the generic subset of a more descriptive untimed label
    # ("Packing" vs "Tray Packing"), keep the descriptive operation name.
    if timed_tokens and untimed_tokens and timed_tokens.issubset(untimed_tokens):
        if not _looks_like_equipment_label(untimed_name):
            return untimed_name

    return timed_name


def _merge_adjacent_similar_steps(patches: List[StationPatch]) -> List[StationPatch]:
    merged: List[StationPatch] = []
    idx = 0
    while idx < len(patches):
        current = patches[idx]
        if idx + 1 >= len(patches):
            merged.append(current)
            break

        nxt = patches[idx + 1]
        current_has_time = current.process_time_min is not None
        next_has_time = nxt.process_time_min is not None

        if _step_names_semantically_similar(current.name, nxt.name) and (current_has_time ^ next_has_time):
            timed = current if current_has_time else nxt
            untimed = nxt if current_has_time else current
            merged_patch = StationPatch(name=_choose_merged_step_name(timed, untimed))
            merged_patch.process_time_min = timed.process_time_min
            merged_patch.servers = timed.servers if timed.servers is not None else untimed.servers
            merged_patch.queue_capacity = timed.queue_capacity if timed.queue_capacity is not None else untimed.queue_capacity
            merged_patch.defect_rate = timed.defect_rate if timed.defect_rate is not None else untimed.defect_rate
            merged.append(merged_patch)
            idx += 2
            continue

        merged.append(current)
        idx += 1

    return merged


def _extract_resource_target_name(sentence: str) -> Optional[str]:
    m = RESOURCE_TARGET_PATTERN.search(sentence)
    if not m:
        return None
    raw = (m.group("name") or "").strip(" ,.;:-")
    if not raw:
        return None
    raw = re.sub(r"^(?:the|a|an)\s+", "", raw, flags=re.IGNORECASE).strip()
    return _normalize_step_name(raw)


def _find_resource_target_idx(
    sentence: str,
    patches: List[StationPatch],
    last_step_idx: Optional[int],
) -> Optional[int]:
    if not patches:
        return None

    step_names = [p.name for p in patches]

    for candidate in (_extract_resource_target_name(sentence), _clean_station_name(sentence, None)):
        if not candidate:
            continue
        resolved = _resolve_step_name(candidate, step_names)
        if not resolved:
            continue
        key = resolved.strip().lower()
        for idx, patch in enumerate(patches):
            if patch.name.strip().lower() == key:
                return idx

    return last_step_idx


def _build_station_patch(sentence: str) -> Optional[StationPatch]:
    process_time_min, time_start = _extract_process_time_min(sentence)
    name = _clean_station_name(sentence, time_start)
    if not name:
        return None

    # Keep receiving/prep context out of the line unless user provided a cycle time.
    # This prevents coreference time-only sentences from attaching to generic intake text.
    if process_time_min is None and "receiv" in name.lower():
        return None

    patch = StationPatch(name=name)
    if process_time_min is not None:
        patch.process_time_min = process_time_min

    servers = _extract_servers(sentence)
    if servers is not None:
        patch.servers = servers

    queue_cap = _extract_queue_capacity(sentence)
    if queue_cap is not None:
        patch.queue_capacity = queue_cap

    quality_rate = _extract_quality_rate(sentence)
    if quality_rate is not None:
        patch.defect_rate = quality_rate

    return patch


def _extract_station_patches(text: str) -> List[StationPatch]:
    numbered_patches, residual_text = _extract_numbered_stage_patches(text)
    patches: List[StationPatch] = list(numbered_patches)
    last_step_idx = len(patches) - 1 if patches else None
    pending_resource = StationPatch(name="__pending__")

    # Classify sentence segments so time-only chunks ("it takes 2 min")
    # attach to the previous real step instead of becoming fake steps.
    for segment in _iter_segments(residual_text):
        sentence_class = _classify_sentence(segment)

        if sentence_class == CLASS_CONFIG:
            continue

        if sentence_class == CLASS_TIME_ONLY:
            if last_step_idx is not None:
                process_time_min, _ = _extract_process_time_min(segment)
                if process_time_min is not None:
                    patches[last_step_idx].process_time_min = process_time_min

                # Time-only chunks can still contain resources/quality details.
                _apply_resource_fields(patches[last_step_idx], segment)
            continue

        if sentence_class == CLASS_RESOURCE_ONLY:
            # Attach standalone resource lines to the named step when possible
            # (for example "there is only 1 soldering station"), otherwise the
            # most recent real step.
            target_idx = _find_resource_target_idx(segment, patches, last_step_idx)
            if target_idx is not None:
                _apply_resource_fields(patches[target_idx], segment)
            else:
                _apply_resource_fields(pending_resource, segment)
            continue

        if sentence_class == CLASS_CONNECTOR:
            continue

        if sentence_class == CLASS_DECISION:
            # Decision/branch lines are not stations; attach fail-rate hints to
            # the current step when present.
            quality_rate = _extract_quality_rate(segment)
            if quality_rate is not None and patches:
                lower_segment = segment.lower()
                target_idx = last_step_idx
                if "test" in lower_segment:
                    for idx, patch in enumerate(patches):
                        if "test" in patch.name.lower():
                            target_idx = idx
                elif "inspect" in lower_segment:
                    for idx, patch in enumerate(patches):
                        if "inspect" in patch.name.lower():
                            target_idx = idx
                if target_idx is not None:
                    patches[target_idx].defect_rate = quality_rate
            continue

        if sentence_class != CLASS_STEP_ACTION:
            continue

        patch = _build_station_patch(segment)
        if patch is None:
            continue

        # "Filling takes 1.5 min" often follows an action line
        # ("coffee filling machine") and should update that step's time.
        if (
            patch.process_time_min is not None
            and last_step_idx is not None
            and _looks_like_named_time_only_sentence(segment)
            and _step_names_semantically_similar(patches[last_step_idx].name, patch.name)
        ):
            target = patches[last_step_idx]
            target.name = _choose_merged_step_name(patch, target)
            target.process_time_min = patch.process_time_min
            _apply_resource_patch(target, patch)
            continue

        # Resource-only lines before the first step should enrich that first step.
        if last_step_idx is None and _has_resource_fields(pending_resource):
            _apply_resource_patch(patch, pending_resource, only_if_missing=True)
            pending_resource = StationPatch(name="__pending__")

        patches.append(patch)
        last_step_idx = len(patches) - 1

    patches = _dedupe_station_patches(patches)
    patches = _merge_adjacent_similar_steps(patches)
    return _dedupe_station_patches(patches)


def _clean_route_name(name: str) -> Optional[str]:
    text = name.strip(" ,.;:-")
    text = re.sub(r"\bfor\s+(?:rework|repair|retest).*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\band\s+go(?:es)?\s+back.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\band\s+return(?:s)?\s+to.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bagain.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*(?:sometimes\s+)?(?:units?|parts?|items?)\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^the\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    return _normalize_step_name(text)


def _looks_like_nonstation_name(name: Optional[str]) -> bool:
    if not name:
        return True
    lower = name.lower().strip()
    if not lower:
        return True
    if DECISION_PREFIX_PATTERN.search(lower):
        return True
    if re.search(r"\b(?:fail(?:s|ed|ure)?|go\s+back|return(?:s|ed)?)\b", lower):
        return True
    tokens = [t for t in re.split(r"[^a-z0-9]+", lower) if t]
    if not tokens:
        return True
    noise = {
        "if",
        "when",
        "whenever",
        "sometimes",
        "they",
        "it",
        "them",
        "go",
        "back",
        "return",
        "returns",
        "returned",
        "fail",
        "fails",
        "failed",
        "failure",
        "and",
        "then",
    }
    if all(t in noise for t in tokens):
        return True
    if tokens[0] in {"they", "it", "them"}:
        return True
    return False


def _infer_rework_source(
    text: str,
    match_start: int,
    station_names: List[str],
) -> Optional[str]:
    if not station_names:
        return None

    before = text[:match_start].lower()
    # Prefer nearest upstream quality gate (testing/inspection) for fail-branch
    # statements like "if they fail, go back to soldering".
    best_quality = None
    best_quality_idx = -1
    for name in station_names:
        lower = name.lower()
        if "test" not in lower and "inspect" not in lower and "quality" not in lower:
            continue
        idx = before.rfind(lower)
        if idx > best_quality_idx:
            best_quality_idx = idx
            best_quality = name
    if best_quality is not None:
        return best_quality

    best_name = None
    best_idx = -1
    for name in station_names:
        idx = before.rfind(name.lower())
        if idx > best_idx:
            best_idx = idx
            best_name = name
    if best_name is not None:
        return best_name

    for preferred in ("testing", "inspection"):
        for name in station_names:
            if preferred in name.lower():
                return name

    return station_names[-1]


def _resolve_step_name(name: Optional[str], known_steps: List[str]) -> Optional[str]:
    if not name:
        return None

    lower = name.lower()
    for step in known_steps:
        if step.lower() == lower:
            return step

    for step in known_steps:
        step_lower = step.lower()
        if lower in step_lower or step_lower in lower:
            return step

    # Fuzzy token overlap for aliases like "soldering station" -> "Soldering & Wiring".
    stop = {"the", "and", "to", "for", "step", "station", "process", "line"}

    def _tokens(value: str) -> set[str]:
        return {t for t in re.findall(r"[a-z0-9]+", value.lower()) if t and t not in stop}

    target_tokens = _tokens(lower)
    if target_tokens:
        best_step = None
        best_score = 0.0
        for step in known_steps:
            step_tokens = _tokens(step)
            if not step_tokens:
                continue
            overlap = len(target_tokens & step_tokens)
            if overlap == 0:
                continue
            score = overlap / max(1, len(target_tokens))
            if score > best_score:
                best_score = score
                best_step = step
        if best_step is not None and best_score >= 0.5:
            return best_step

    return name


def _extract_rework_links(text: str, station_names: List[str]) -> List[ReworkLink]:
    links: List[ReworkLink] = []

    for pattern in (REWORK_PATTERN, REWORK_PATTERN_ALT):
        for m in pattern.finditer(text):
            from_raw = _clean_route_name(m.group("from"))
            to_raw = _clean_route_name(m.group("to"))

            from_step = _resolve_step_name(from_raw, station_names)
            to_step = _resolve_step_name(to_raw, station_names)

            if _looks_like_nonstation_name(from_step):
                from_step = _infer_rework_source(text, m.start(), station_names)
            if _looks_like_nonstation_name(to_step):
                to_step = None

            if not from_step or not to_step:
                continue
            if from_step.lower() == to_step.lower():
                continue

            links.append(ReworkLink(from_step=from_step, to_step=to_step))

    # Scrap/reject decisions are fail branches to an exit node, not process stations.
    for m in SCRAP_DECISION_PATTERN.finditer(text):
        from_raw = _clean_route_name(m.group("from_a") or m.group("from_b") or "")
        from_step = _resolve_step_name(from_raw, station_names)
        if _looks_like_nonstation_name(from_step):
            from_step = _infer_rework_source(text, m.start(), station_names)
        if not from_step:
            continue
        links.append(ReworkLink(from_step=from_step, to_step="Scrap Exit"))

    return _dedupe_rework_links(links)


def _ensure_steps_for_rework_links(
    patches: List[StationPatch],
    links: List[ReworkLink],
) -> List[StationPatch]:
    if not links:
        return patches

    names_seen = {p.name.strip().lower() for p in patches if p.name.strip()}
    completed = list(patches)

    for link in links:
        for endpoint in (link.from_step, link.to_step):
            normalized = endpoint.strip()
            if not normalized:
                continue
            if _is_virtual_exit_step(normalized):
                continue
            key = normalized.lower()
            if key in names_seen:
                continue
            completed.append(StationPatch(name=normalized))
            names_seen.add(key)

    return _dedupe_station_patches(completed)


def _build_process_graph(
    patches: List[StationPatch],
    rework_links: List[ReworkLink],
    interarrival_min: Optional[float],
    horizon_min: Optional[float],
    replications: Optional[int],
) -> ProcessGraph:
    step_names = [p.name for p in patches]
    by_name: Dict[str, StationPatch] = {p.name.strip().lower(): p for p in patches}

    edges: List[ProcessEdge] = []
    decisions: List[ProcessDecision] = []
    seen_edges = set()

    def add_edge(edge: ProcessEdge) -> None:
        key = (
            edge.from_step.strip().lower(),
            edge.to_step.strip().lower(),
            edge.edge_type,
            (edge.condition or "").strip().lower(),
        )
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges.append(edge)

    for idx in range(len(step_names) - 1):
        add_edge(
            ProcessEdge(
                from_step=step_names[idx],
                to_step=step_names[idx + 1],
                edge_type="main",
                condition="pass",
            )
        )

    name_to_idx = {name.strip().lower(): idx for idx, name in enumerate(step_names)}
    for link in rework_links:
        from_name = _resolve_step_name(link.from_step, step_names)
        to_name = _resolve_step_name(link.to_step, step_names)
        if not from_name:
            continue

        from_idx = name_to_idx.get(from_name.strip().lower())
        if from_idx is None:
            continue

        source_patch = by_name.get(from_name.strip().lower())
        fail_prob = source_patch.defect_rate if source_patch is not None else None

        if _is_virtual_exit_step(link.to_step):
            pass_to = step_names[from_idx + 1] if from_idx + 1 < len(step_names) else None
            add_edge(
                ProcessEdge(
                    from_step=from_name,
                    to_step="Scrap Exit",
                    edge_type="scrap_fail",
                    condition="fail",
                    probability=fail_prob,
                )
            )
            if pass_to is not None:
                pass_prob = None
                if fail_prob is not None:
                    pass_prob = max(0.0, min(1.0, 1.0 - fail_prob))
                add_edge(
                    ProcessEdge(
                        from_step=from_name,
                        to_step=pass_to,
                        edge_type="pass",
                        condition="pass",
                        probability=pass_prob,
                    )
                )
            decisions.append(
                ProcessDecision(
                    at_step=from_name,
                    fail_to="Scrap Exit",
                    fail_probability=fail_prob,
                    pass_to=pass_to,
                )
            )
            continue

        if not to_name:
            continue
        to_idx = name_to_idx.get(to_name.strip().lower())
        if to_idx is None:
            continue

        add_edge(
            ProcessEdge(
                from_step=from_name,
                to_step=to_name,
                edge_type="rework_fail",
                condition="fail",
                probability=fail_prob,
            )
        )

        pass_to = step_names[from_idx + 1] if from_idx + 1 < len(step_names) else None
        if pass_to is not None:
            pass_prob = None
            if fail_prob is not None:
                pass_prob = max(0.0, min(1.0, 1.0 - fail_prob))
            add_edge(
                ProcessEdge(
                    from_step=from_name,
                    to_step=pass_to,
                    edge_type="pass",
                    condition="pass",
                    probability=pass_prob,
                )
            )

        # Default loop closure: after rework at target, return to the quality gate.
        add_edge(
            ProcessEdge(
                from_step=to_name,
                to_step=from_name,
                edge_type="rework_return",
                condition="rework_done",
            )
        )

        decisions.append(
            ProcessDecision(
                at_step=from_name,
                fail_to=to_name,
                fail_probability=fail_prob,
                pass_to=pass_to,
            )
        )

    return ProcessGraph(
        steps=step_names,
        edges=edges,
        decisions=decisions,
        config=ProcessGraphConfig(
            interarrival_min=interarrival_min,
            horizon_min=horizon_min,
            replications=replications,
        ),
    )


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
    result.rework_links = _extract_rework_links(
        text,
        [p.name for p in result.station_patches],
    )
    result.station_patches = _ensure_steps_for_rework_links(
        result.station_patches,
        result.rework_links,
    )
    result.process_graph = _build_process_graph(
        result.station_patches,
        result.rework_links,
        result.interarrival_min,
        result.horizon_min,
        result.replications,
    )

    return result


def parse_arrival_message(text: str) -> ParseResult:
    text = text.strip()
    result = ParseResult()
    if not text:
        result.warnings.append("Message was empty.")
        return result

    result.interarrival_min = _extract_interarrival_relaxed(text)
    return result


def parse_horizon_message(text: str) -> ParseResult:
    text = text.strip()
    result = ParseResult()
    if not text:
        result.warnings.append("Message was empty.")
        return result

    result.horizon_min = _extract_horizon(text)
    return result


def parse_fail_rate_message(text: str) -> Optional[float]:
    raw = (text or "").strip().lower()
    if not raw:
        return None

    percent_match = re.search(r"(?P<value>\d+(?:\.\d+)?)\s*(?:%|percent)(?:\b|$)", raw, re.IGNORECASE)
    if percent_match:
        value = float(percent_match.group("value")) / 100.0
        return max(0.0, min(1.0, value))

    numeric_match = re.fullmatch(r"(?P<value>\d+(?:\.\d+)?)", raw)
    if not numeric_match:
        return None

    value = float(numeric_match.group("value"))
    if value < 0:
        return None
    if value <= 1.0:
        return value
    if value <= 100.0:
        return value / 100.0
    return None
