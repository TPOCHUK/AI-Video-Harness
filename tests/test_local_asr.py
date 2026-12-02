"""Opt-in actual CPU ASR smoke test, separate from deterministic fixture backend tests."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_video_harness.models import Transcript
from ai_video_harness.pipeline import run_pipeline


@pytest.mark.asr
@pytest.mark.integration
def test_actual_local_asr(tmp_path, config):
    model = os.environ.get("HARNESS_TEST_MODEL")
    if not model:
        pytest.skip("Set HARNESS_TEST_MODEL to local CTranslate2 weights to run actual ASR")
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg unavailable")
    video = tmp_path / "speech.mp4"
    text = "Hello world. This is a local speech recognition test. We keep the original video safe."
    result = subprocess.run(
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
            "color=c=blue:s=160x120:r=10:d=12",
            "-f",
            "lavfi",
            "-i",
            f"flite=text='{text}':voice=slt",
            "-af",
            "apad=pad_dur=1",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(video),
        ],
        capture_output=True,
        timeout=30,
    )
    if result.returncode and b"No such filter" in result.stderr:
        pytest.skip("FFmpeg lacks optional flite synthesizer")
    assert result.returncode == 0, result.stderr.decode()
    config = config.model_copy(
        update={
            "model": str(Path(model).resolve()),
            "language": "en",
            "command_timeout_seconds": 180,
        }
    )
    state = run_pipeline(video, config, "real-asr")
    transcript = Transcript.model_validate_json(
        (config.runs_dir / state.run_id / "transcript.json").read_text()
    )
    assert transcript.backend == "faster-whisper"
    assert transcript.segments
    assert any(s.words for s in transcript.segments)
    assert "hello" in " ".join(s.text.lower() for s in transcript.segments)
    resumed = run_pipeline(video, config, state.run_id)
    assert resumed.stages["transcript"].reused
