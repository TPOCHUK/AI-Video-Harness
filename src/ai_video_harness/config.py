import tomllib
from pathlib import Path

from pydantic import Field

from .models import Contract


class Settings(Contract):
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    model: str = "tiny"
    language: str | None = None
    threads: int = Field(default=2, ge=1, le=8)
    silence_db: float = Field(default=-35, lt=0)
    silence_min_seconds: float = Field(default=0.6, gt=0)
    pause_padding_seconds: float = Field(default=0.15, ge=0)
    max_attempts: int = Field(default=2, ge=1, le=3)
    command_timeout_seconds: int = Field(default=3600, gt=0)

    @classmethod
    def load(cls, path: Path | None):
        return cls.model_validate(tomllib.loads(path.read_text()) if path else {})
