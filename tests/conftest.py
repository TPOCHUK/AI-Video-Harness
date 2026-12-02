import shutil
import subprocess
from pathlib import Path

import pytest

from ai_video_harness.config import Settings
from ai_video_harness.models import Segment, Transcript, Word


@pytest.fixture
def config(tmp_path):
    return Settings(
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
        retry_delay_seconds=0,
        command_timeout_seconds=60,
    )


@pytest.fixture
def video(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg/FFprobe unavailable")
    path = tmp_path / "synthetic video.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x120:r=10:d=3",
            "-f",
            "lavfi",
            "-i",
            "aevalsrc=if(between(t\\,1\\,2)\\,0.2*sin(440*2*PI*t)\\,0):s=16000:d=3",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return path


class FakeBackend:
    calls = 0

    def identity(self):
        return "test-backend-v1"

    def transcribe(self, audio: Path, audio_sha256: str):
        self.calls += 1
        return Transcript(
            language="en",
            backend="test",
            model_identity=self.identity(),
            audio_sha256=audio_sha256,
            segments=[
                Segment(
                    start=1,
                    end=2,
                    text="Synthetic fixture",
                    words=[Word(start=1, end=2, text="fixture")],
                )
            ],
        )


@pytest.fixture
def backend():
    return FakeBackend()
