from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class StationSpec(BaseModel):
    name: str
    process_time_min: Optional[float] = None
    servers: int = 1
    queue_capacity: Optional[int] = None
    defect_rate: float = 0.0


class StationPatch(BaseModel):
    name: str
    process_time_min: Optional[float] = None
    servers: Optional[int] = None
    queue_capacity: Optional[int] = None
    defect_rate: Optional[float] = None


class ReworkLink(BaseModel):
    from_step: str
    to_step: str


class ProcessEdge(BaseModel):
    from_step: str
    to_step: str
    edge_type: str
    condition: Optional[str] = None
    probability: Optional[float] = None


class ProcessDecision(BaseModel):
    at_step: str
    fail_to: str
    fail_probability: Optional[float] = None
    pass_to: Optional[str] = None


class ProcessGraphConfig(BaseModel):
    interarrival_min: Optional[float] = None
    horizon_min: Optional[float] = None
    replications: Optional[int] = None


class ProcessGraph(BaseModel):
    steps: List[str] = Field(default_factory=list)
    edges: List[ProcessEdge] = Field(default_factory=list)
    decisions: List[ProcessDecision] = Field(default_factory=list)
    config: ProcessGraphConfig = Field(default_factory=ProcessGraphConfig)


class ProcessSpec(BaseModel):
    stations: List[StationSpec] = Field(default_factory=list)
    rework_links: List[ReworkLink] = Field(default_factory=list)
    interarrival_min: Optional[float] = None
    horizon_min: Optional[float] = None
    replications: int = 30


class ParseResult(BaseModel):
    station_patches: List[StationPatch] = Field(default_factory=list)
    rework_links: List[ReworkLink] = Field(default_factory=list)
    process_graph: Optional[ProcessGraph] = None
    interarrival_min: Optional[float] = None
    horizon_min: Optional[float] = None
    replications: Optional[int] = None
    warnings: List[str] = Field(default_factory=list)


class StationMetrics(BaseModel):
    name: str
    utilization: float
    avg_wait_min: float
    avg_queue_len: float
    processed_jobs: int
    dropped_jobs: int
    defected_jobs: int


class SimulationSeriesPoint(BaseModel):
    minute: float
    throughput: float
    wip: float


class SimulationSeries(BaseModel):
    sample_interval_min: float
    points: List[SimulationSeriesPoint] = Field(default_factory=list)


class SimulationSummary(BaseModel):
    throughput_mean: float
    throughput_p10: float
    throughput_p90: float
    avg_cycle_time_min: float
    wip_at_horizon: float
    bottleneck_station: str
    station_metrics: List[StationMetrics]
    recommendations: List[str]
    what_if_plus_one_server_throughput: Optional[float] = None
    what_if_plus_one_server_uplift_pct: Optional[float] = None
    assumptions_used: List[str] = Field(default_factory=list)
    benchmark_profile: str = ""
    benchmark_notes: List[str] = Field(default_factory=list)
    benchmark_findings: List[str] = Field(default_factory=list)
    improvement_plan: List[str] = Field(default_factory=list)
    time_series: Optional[SimulationSeries] = None


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    reply: str
    followup_question: Optional[str]
    needs_followup: bool
    can_simulate: bool
    awaiting_improvement_confirmation: bool = False
    extracted_process: ProcessSpec
    simulation: Optional[SimulationSummary]
    improved_simulation: Optional[SimulationSummary] = None
    improvement_changes: List[str] = Field(default_factory=list)


class SessionState(BaseModel):
    process: ProcessSpec = Field(default_factory=ProcessSpec)
    messages: List[Dict[str, str]] = Field(default_factory=list)
    awaiting_improvement_confirmation: bool = False
    last_simulation: Optional[SimulationSummary] = None
    pending_state: Optional[str] = None
    pending_step_name: Optional[str] = None
    pending_quality_step: Optional[str] = None
