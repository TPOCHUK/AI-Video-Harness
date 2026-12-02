"""Opt-in real model test. No network download performed by this test."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_video_harness.config import Settings
from ai_video_harness.models import Transcript
from ai_video_harness.pipeline import run
from ai_video_harness.storage import read


@pytest.mark.asr
@pytest.mark.integration
def test_local_whisper_on_synthetic_speech(tmp_path):
    model = os.environ.get("AVH_TEST_MODEL")
    if not model or not Path(model).is_dir() or not shutil.which("espeak"):
        pytest.skip("Set AVH_TEST_MODEL to local model and install espeak for real ASR check")
    audio = tmp_path / "speech.wav"
    subprocess.run(
        ["espeak", "-w", str(audio), "Hello world. This is a video editing test."], check=True
    )
    source = tmp_path / "speech.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=160x120:r=10",
            "-i",
            str(audio),
            "-shortest",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    config = Settings(model=model, language="en")
    directory = run(source, tmp_path / "runs", config, "real-asr")
    transcript = read(directory / "transcript.json", Transcript)
    assert transcript.segments and any(s.words for s in transcript.segments)
    text = " ".join(s.text for s in transcript.segments).lower()
    assert "hello" in text and "test" in text
    before = (directory / "transcript.json").stat().st_mtime_ns
    run(source, tmp_path / "runs", config, "real-asr")
    assert (directory / "transcript.json").stat().st_mtime_ns == before
