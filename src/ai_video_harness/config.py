import os
from pathlib import Path

from pydantic import Field

from .models import Contract


class Settings(Contract):
    runs_dir: Path = Path("runs")
    cache_dir: Path = Path("cache")
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    model: str = "tiny"
    language: str | None = None
    cpu_threads: int = Field(default=2, ge=1, le=8)
    beam_size: int = Field(default=1, ge=1, le=5)
    silence_db: float = Field(default=-35, ge=-100, le=-1)
    silence_min_seconds: float = Field(default=0.6, gt=0)
    speech_padding_seconds: float = Field(default=0.2, ge=0)
    min_candidate_seconds: float = Field(default=0.25, gt=0)
    command_timeout_seconds: float = Field(default=600, gt=0)
    max_run_seconds: float = Field(default=3600, gt=0)
    max_attempts: int = Field(default=2, ge=1, le=5)
    retry_delay_seconds: float = Field(default=0.5, ge=0, le=30)

    @classmethod
    def load(cls, path: Path | None = None):
        data = (
            cls.model_validate_json(path.read_text(encoding="utf-8")).model_dump() if path else {}
        )
        for key in ("runs_dir", "cache_dir", "ffmpeg", "ffprobe"):
            if value := os.environ.get("HARNESS_" + key.upper()):
                data[key] = value
        return cls.model_validate(data)
