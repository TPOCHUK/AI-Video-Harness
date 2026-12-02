"""Versioned contracts. All times are seconds on the selected source audio timeline."""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: Literal[1] = 1


class Interval(Contract):
    start: float = Field(ge=0)
    end: float = Field(ge=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class Word(Interval):
    text: str
    probability: float | None = Field(default=None, ge=0, le=1)


class Segment(Interval):
    text: str
    words: list[Word] = Field(default_factory=list)


class Transcript(Contract):
    backend: str
    model: str
    language: str | None = None
    segments: list[Segment]


class Metadata(Contract):
    duration: float = Field(gt=0)
    audio_stream: int = Field(ge=0)
    audio_offset: float
    video_stream: int = Field(ge=0)
    ffprobe: dict[str, Any]


class Silences(Contract):
    intervals: list[Interval]


class Candidate(Interval):
    source_sha256: str
    source_stream: int
    reason: str = "acoustic_silence"
    requires_review: bool = True
    approved: bool = False


class CutCandidates(Contract):
    source_path: str
    source_sha256: str
    duration: float
    candidates: list[Candidate]
    # Identity mapping: V0.1 never applies cuts or changes source media.
    mapping: list[Interval]
    timeline: str = "source format start, seconds"


class Status(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Artifact(Contract):
    path: str
    sha256: str


class StageRecord(Contract):
    status: Status = Status.PENDING
    attempts: int = 0
    elapsed_seconds: float = 0
    inputs: dict[str, str] = Field(default_factory=dict)
    outputs: list[Artifact] = Field(default_factory=list)
    gate: str = "pending"
    error: str | None = None
    token_usage: int | None = None
    cost_usd: float | None = None


class PipelineState(Contract):
    run_id: str
    source_path: str
    source_sha256: str
    config: dict[str, Any]
    tool_versions: dict[str, str]
    status: Status = Status.PENDING
    stages: dict[str, StageRecord] = Field(default_factory=dict)
