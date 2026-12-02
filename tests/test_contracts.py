import pytest
from pydantic import ValidationError

from ai_video_harness.artifacts import reference, run_lock, verified, write_json
from ai_video_harness.config import Settings
from ai_video_harness.cuts import propose_cuts
from ai_video_harness.media import parse_silence
from ai_video_harness.models import Interval, Metadata, Segment, SilenceReport, Transcript, Word


@pytest.mark.parametrize("start,end", [(1, 1), (2, 1), (-1, 1), (0, float("inf"))])
def test_invalid_intervals(start, end):
    with pytest.raises(ValidationError):
        Interval(start=start, end=end)


def test_word_bounds_and_transcript_order():
    with pytest.raises(ValidationError):
        Segment(start=0, end=1, text="x", words=[Word(start=0, end=2, text="x")])
    with pytest.raises(ValidationError):
        Transcript(
            language="en",
            backend="test",
            model_identity="test",
            audio_sha256="test",
            segments=[Segment(start=1, end=2, text="a"), Segment(start=0, end=1, text="b")],
        )


def test_parse_leading_trailing_silence():
    result = parse_silence("silence_start: -0.01\nsilence_end: 1.5\nsilence_start: 3", 4)
    assert [(s.start, s.end) for s in result] == [(0, 1.5), (3, 4)]
    assert parse_silence("no silence", 4) == []


def test_conservative_candidates(config):
    metadata = Metadata(
        source_sha256="source",
        duration=10,
        video_stream=0,
        audio_stream=1,
        video_codec="mpeg4",
        audio_codec="aac",
        timeline_origin=0,
    )
    silence = SilenceReport(
        duration=10,
        threshold_db=-35,
        min_seconds=0.6,
        intervals=[
            Interval(start=0, end=2),
            Interval(start=3, end=5),
            Interval(start=6, end=6.3),
            Interval(start=8, end=10),
        ],
    )
    transcript = Transcript(
        language="en",
        backend="test",
        model_identity="test",
        audio_sha256="audio",
        segments=[Segment(start=3, end=4, text="quiet")],
    )
    cuts = propose_cuts(metadata, silence, transcript, config)
    assert [(c.start, c.end) for c in cuts.candidates] == [(0.2, 1.8), (8.2, 9.8)]
    assert cuts.applied_cuts == []
    assert cuts.source_mapping[0].end == cuts.source_mapping[0].output_end == 10
    assert all(c.requires_review for c in cuts.candidates)


def test_atomic_storage_lock_and_digest(tmp_path):
    path = tmp_path / "artifact.json"
    write_json(path, Interval(start=0, end=1))
    ref = reference(path, tmp_path)
    assert verified(ref, tmp_path)
    path.write_text("corrupt")
    assert not verified(ref, tmp_path)
    with run_lock(tmp_path):
        with pytest.raises(RuntimeError, match="locked"):
            with run_lock(tmp_path):
                pass
    assert not (tmp_path / ".lock").exists()
    ref.path = "../outside"
    assert not verified(ref, tmp_path)


def test_environment_configuration(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"cpu_threads": 1, "runs_dir": "custom"}')
    monkeypatch.setenv("HARNESS_RUNS_DIR", "environment-runs")
    settings = Settings.load(path)
    assert str(settings.runs_dir) == "environment-runs"
    assert settings.cpu_threads == 1
    with pytest.raises(ValidationError):
        Settings(cpu_threads=0)
