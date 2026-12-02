"""Versioned contracts. All time values are seconds relative to the source start."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: Literal[1] = 1


class Interval(Contract):
    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("interval end must be after start")
        return self


class Word(Interval):
    text: str
    probability: float | None = Field(default=None, ge=0, le=1)


class Segment(Interval):
    text: str
    words: list[Word] = Field(default_factory=list)

    @model_validator(mode="after")
    def contained(self):
        previous = self.start
        for word in self.words:
            if word.start < previous - 0.02 or word.end > self.end + 0.02:
                raise ValueError("word timestamps must be ordered and inside segment")
            previous = word.end
        return self


class Transcript(Contract):
    language: str
    backend: str
    model_identity: str
    audio_sha256: str
    segments: list[Segment]

    @model_validator(mode="after")
    def ordered(self):
        previous = 0.0
        for segment in self.segments:
            if segment.start < previous - 0.02:
                raise ValueError("overlapping or unordered transcript segments")
            previous = segment.end
        return self


class Metadata(Contract):
    source_sha256: str
    duration: float = Field(gt=0)
    video_stream: int = Field(ge=0)
    audio_stream: int = Field(ge=0)
    video_codec: str
    audio_codec: str
    timeline_origin: float


class AudioArtifact(Contract):
    path: str
    sha256: str
    duration: float = Field(gt=0)
    sample_rate: Literal[16000] = 16000
    channels: Literal[1] = 1


class SilenceReport(Contract):
    duration: float = Field(gt=0)
    threshold_db: float
    min_seconds: float = Field(gt=0)
    intervals: list[Interval]

    @model_validator(mode="after")
    def bounded(self):
        previous = 0.0
        for interval in self.intervals:
            if interval.start < previous or interval.end > self.duration:
                raise ValueError("silence intervals must be ordered and within audio bounds")
            previous = interval.end
        return self


class SourceMapping(Interval):
    source_sha256: str
    output_start: float = Field(ge=0)
    output_end: float = Field(gt=0)

    @model_validator(mode="after")
    def same_duration(self):
        if abs((self.output_end - self.output_start) - (self.end - self.start)) > 0.000001:
            raise ValueError("source/output mapping durations differ")
        return self


class CutCandidate(Interval):
    reason: Literal["silence_without_asr_overlap"] = "silence_without_asr_overlap"
    requires_review: Literal[True] = True


class CutPlan(Contract):
    source_sha256: str
    candidates: list[CutCandidate]
    # Identity mapping: V0.1 proposes cuts but applies none.
    source_mapping: list[SourceMapping]
    applied_cuts: list[Interval] = Field(default_factory=list, max_length=0)
    review_status: Literal["needs_review"] = "needs_review"

    @model_validator(mode="after")
    def identity_mapping(self):
        if len(self.source_mapping) != 1:
            raise ValueError("V0.1 requires one identity source mapping")
        mapping = self.source_mapping[0]
        if (
            mapping.start != 0
            or mapping.output_start != 0
            or mapping.end != mapping.output_end
            or mapping.source_sha256 != self.source_sha256
        ):
            raise ValueError("V0.1 requires identity source mapping")
        previous = 0.0
        for candidate in self.candidates:
            if candidate.start < previous or candidate.end > mapping.end:
                raise ValueError("cut candidates must be ordered and within source bounds")
            previous = candidate.end
        return self


class Status(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ArtifactRef(Contract):
    path: str
    sha256: str


class StageInput(Contract):
    source_sha256: str
    config_sha256: str
    artifacts: list[ArtifactRef] = Field(default_factory=list)


class GateResult(Contract):
    criterion: str
    verdict: Literal["passed", "failed"]
    evidence: str


class StageOutput(Contract):
    artifacts: list[ArtifactRef]
    gates: list[GateResult]


class Usage(Contract):
    elapsed_seconds: float = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0, ge=0)


class StageRecord(Contract):
    status: Status = Status.PENDING
    attempts: int = 0
    inputs: StageInput | None = None
    outputs: StageOutput | None = None
    usage: Usage = Field(default_factory=Usage)
    error: str | None = None
    reused: bool = False


class PipelineState(Contract):
    run_id: str
    source: str
    source_sha256: str
    config_sha256: str
    status: Status = Status.PENDING
    stages: dict[str, StageRecord] = Field(default_factory=dict)
    usage: Usage = Field(default_factory=Usage)
