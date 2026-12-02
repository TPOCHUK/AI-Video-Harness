import json
import shutil
import subprocess

import pytest
from pydantic import ValidationError

from ai_video_harness.config import Settings
from ai_video_harness.cuts import candidates, validate_transcript
from ai_video_harness.media import parse_silences
from ai_video_harness.models import Interval, Metadata, Segment, Status, Transcript, Word
from ai_video_harness.pipeline import run, run_lock
from ai_video_harness.storage import digest


class StubASR:
    """Deterministic test double, never evidence of actual recognition quality."""

    identity = "test-double-v1"

    def __init__(self, failures=0):
        self.calls = 0
        self.failures = failures

    def transcribe(self, audio, config):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError("injected ASR failure")
        return Transcript(
            backend=self.identity,
            model="test",
            language="en",
            segments=[
                Segment(
                    start=0.1,
                    end=0.8,
                    text="Synthetic",
                    words=[Word(start=0.1, end=0.8, text="Synthetic")],
                )
            ],
        )


@pytest.fixture
def video(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg tools not installed")
    path = tmp_path / "source with spaces.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x120:r=10:d=3",
            "-f",
            "lavfi",
            "-i",
            "aevalsrc=if(lt(t\\,1)\\,0.2*sin(440*2*PI*t)\\,0):s=16000:d=3",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )
    return path


def test_contracts_and_timestamps():
    for start, end in [(1, 1), (2, 1), (-1, 1), (0, float("inf"))]:
        with pytest.raises(ValidationError):
            Interval(start=start, end=end)
    with pytest.raises(ValidationError):
        Settings(threads=0)
    invalid = Transcript(
        backend="test",
        model="test",
        segments=[Segment(start=0, end=1, text="x", words=[Word(start=0.5, end=2, text="x")])],
    )
    with pytest.raises(ValueError, match="Word"):
        validate_transcript(invalid, 3)


def test_silence_edges_and_safe_candidates():
    silences = parse_silences("silence_start: -0.1\nsilence_end: 1.5\nsilence_start: 2.0", 4)
    assert [(s.start, s.end) for s in silences.intervals] == [(0, 1.5), (2, 4)]
    transcript = Transcript(
        backend="test", model="test", segments=[Segment(start=0, end=1, text="speech")]
    )
    meta = Metadata(duration=4, audio_stream=1, video_stream=0, audio_offset=0, ffprobe={})
    result = candidates("source", "hash", meta, silences, transcript, Settings())
    assert len(result.candidates) == 1
    assert result.candidates[0].start == 2.15
    assert result.candidates[0].requires_review and not result.candidates[0].approved
    assert result.mapping == [Interval(start=0, end=4)]


@pytest.mark.integration
def test_full_pipeline_cache_integrity_and_identity(video, tmp_path):
    asr = StubASR()
    original = digest(video)
    root = tmp_path / "runs"
    directory = run(video, root, Settings(), "test", asr)
    state = json.loads((directory / "state.json").read_text())
    assert state["status"] == "succeeded"
    assert len(state["stages"]) == 5
    assert all(s["gate"] == "passed" for s in state["stages"].values())
    cuts = json.loads((directory / "cut_candidates.json").read_text())
    assert cuts["candidates"] and cuts["source_sha256"] == original
    run(video, root, Settings(), "test", asr)
    assert asr.calls == 1
    (directory / "transcript.json").write_text("broken")
    run(video, root, Settings(), "test", asr)
    assert asr.calls == 2
    assert digest(video) == original
    with pytest.raises(ValueError, match="identity"):
        run(video, root, Settings(silence_db=-40), "test", asr)
    video.write_bytes(video.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="identity"):
        run(video, root, Settings(), "test", asr)


@pytest.mark.integration
def test_failure_resume_and_bounded_retries(video, tmp_path):
    asr = StubASR(failures=2)
    root = tmp_path / "runs"
    with pytest.raises(RuntimeError, match="transcript"):
        run(video, root, Settings(), "resume", asr)
    state_path = root / "resume" / "state.json"
    failed = json.loads(state_path.read_text())
    assert failed["status"] == Status.FAILED
    assert failed["stages"]["transcript"]["attempts"] == 2
    assert "candidates" not in failed["stages"]
    run(video, root, Settings(), "resume", asr)
    resumed = json.loads(state_path.read_text())
    assert resumed["stages"]["audio"]["attempts"] == 1
    assert resumed["stages"]["transcript"]["attempts"] == 3


@pytest.mark.integration
def test_no_audio_fails_gate(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg not installed")
    source = tmp_path / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=1",
            "-an",
            "-c:v",
            "mpeg4",
            str(source),
        ],
        check=True,
    )
    with pytest.raises(RuntimeError, match="both video and audio"):
        run(source, tmp_path / "runs", Settings(), "missing", StubASR())
    state = json.loads((tmp_path / "runs/missing/state.json").read_text())
    assert state["stages"]["metadata"]["gate"] == "failed"


def test_run_id_and_exclusive_lock(tmp_path):
    source = tmp_path / "input"
    source.touch()
    with pytest.raises(ValueError, match="Run ID"):
        run(source, tmp_path, Settings(), "../escape", StubASR())
    with run_lock(tmp_path), pytest.raises(RuntimeError, match="locked"), run_lock(tmp_path):
        pass


@pytest.mark.integration
def test_cli_failure_is_nonzero(video, tmp_path):
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ai_video_harness.cli",
            str(video),
            "--runs",
            str(tmp_path / "runs"),
            "--run-id",
            "../bad",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "Run ID" in result.stderr


def test_source_inside_run_is_rejected(tmp_path):
    directory = tmp_path / "runs" / "danger"
    directory.mkdir(parents=True)
    source = directory / "audio.wav"
    source.write_bytes(b"private-source")
    with pytest.raises(ValueError, match="outside"):
        run(source, tmp_path / "runs", Settings(), "danger", StubASR())
    assert source.read_bytes() == b"private-source"


def test_tool_timeout_and_failure():
    import sys

    from ai_video_harness.media import command

    with pytest.raises(subprocess.TimeoutExpired):
        command([sys.executable, "-c", "import time; time.sleep(2)"], 0.01)
    with pytest.raises(RuntimeError, match="exited 3"):
        command([sys.executable, "-c", "raise SystemExit(3)"], 10)


def test_whisper_adapter_contract(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    from ai_video_harness.asr import FasterWhisper

    class Model:
        def __init__(self, model, **kwargs):
            assert kwargs["device"] == "cpu" and kwargs["compute_type"] == "int8"
            assert kwargs["num_workers"] == 1

        def transcribe(self, audio, **kwargs):
            assert kwargs["word_timestamps"] is True and kwargs["beam_size"] == 1
            word = SimpleNamespace(start=0.1, end=0.5, word=" hello", probability=0.9)
            segment = SimpleNamespace(start=0, end=1, text=" hello", words=[word])
            return iter([segment]), SimpleNamespace(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    transcript = FasterWhisper().transcribe(tmp_path / "audio.wav", Settings())
    assert transcript.segments[0].words[0].text == " hello"
    validate_transcript(transcript, 1)


@pytest.mark.integration
def test_cli_success_through_real_pipeline(video, tmp_path, monkeypatch):
    import sys

    from ai_video_harness import cli, pipeline

    monkeypatch.setattr(
        cli,
        "run",
        lambda source, root, config, run_id: pipeline.run(source, root, config, run_id, StubASR()),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["ai-video-harness", str(video), "--runs", str(tmp_path / "cli-runs"), "--run-id", "cli"],
    )
    assert cli.main() == 0
    state = json.loads((tmp_path / "cli-runs/cli/state.json").read_text())
    assert state["status"] == "succeeded"
    assert (tmp_path / "cli-runs/cli/cut_candidates.json").is_file()
