import json

import pytest

from ai_video_harness.artifacts import digest
from ai_video_harness.media import ToolError
from ai_video_harness.models import PipelineState, Status
from ai_video_harness.pipeline import run_pipeline

pytestmark = pytest.mark.integration


def read_state(config, run_id):
    return PipelineState.model_validate_json((config.runs_dir / run_id / "state.json").read_text())


def test_pipeline_resume_and_cache(video, config, backend):
    original = digest(video)
    state = run_pipeline(video, config, "first", backend)
    assert state.status == Status.SUCCEEDED
    assert all(s.outputs.gates[0].verdict == "passed" for s in state.stages.values())
    assert backend.calls == 1
    again = run_pipeline(video, config, "first", backend)
    assert all(s.reused for s in again.stages.values())
    assert backend.calls == 1
    run_pipeline(video, config, "second", backend)
    assert backend.calls == 1  # Cross-run transcript cache.
    root = config.runs_dir / "first"
    cuts = json.loads((root / "cuts.json").read_text())
    assert len(cuts["candidates"]) == 2
    assert cuts["source_mapping"][0]["source_sha256"] == original
    assert digest(video) == original
    events = [json.loads(line) for line in (root / "events.jsonl").read_text().splitlines()]
    assert any(e["event"] == "stage_reused" for e in events)


def test_corrupt_artifact_rebuilds_downstream(video, config, backend):
    run_pipeline(video, config, "corrupt", backend)
    (config.runs_dir / "corrupt" / "audio.wav").write_bytes(b"broken")
    state = run_pipeline(video, config, "corrupt", backend)
    assert state.stages["metadata"].reused
    assert not state.stages["audio"].reused
    assert not state.stages["cuts"].reused
    assert backend.calls == 1


def test_failure_resume_and_schema_gate(video, config, backend, monkeypatch):
    original = backend.transcribe

    def broken(*args):
        value = original(*args)
        value.segments[0].end = 100
        return value

    monkeypatch.setattr(backend, "transcribe", broken)
    with pytest.raises(ValueError, match="duration"):
        run_pipeline(video, config, "failure", backend)
    state = read_state(config, "failure")
    assert state.status == Status.FAILED
    assert state.stages["transcript"].status == Status.FAILED
    assert state.stages["transcript"].outputs.gates[0].verdict == "failed"
    assert not (config.runs_dir / "failure" / ".lock").exists()
    monkeypatch.setattr(backend, "transcribe", original)
    result = run_pipeline(video, config, "failure", backend)
    assert result.status == Status.SUCCEEDED
    assert result.stages["silence"].reused


def test_retry_bounds_and_pending_downstream(video, config, backend, monkeypatch):
    import ai_video_harness.pipeline as module

    run_pipeline(video, config, "retry", backend)
    (config.runs_dir / "retry" / "silence.json").write_text("bad")
    calls = []

    def failure(*args):
        calls.append(1)
        raise ToolError("synthetic tool failure")

    monkeypatch.setattr(module, "detect_silence", failure)
    with pytest.raises(ToolError):
        run_pipeline(video, config, "retry", backend)
    state = read_state(config, "retry")
    assert len(calls) == config.max_attempts
    assert state.stages["cuts"].status == Status.PENDING
    assert state.stages["silence"].status == Status.FAILED


def test_resume_rejects_config_source_changes_and_unsafe_id(video, config, backend):
    run_pipeline(video, config, "immutable", backend)
    changed = config.model_copy(update={"beam_size": 2})
    with pytest.raises(ValueError, match="unchanged"):
        run_pipeline(video, changed, "immutable", backend)
    video.write_bytes(video.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="unchanged"):
        run_pipeline(video, config, "immutable", backend)
    with pytest.raises(ValueError, match="run_id"):
        run_pipeline(video, config, "../escape", backend)


def test_corrupt_cache_recomputed(video, config, backend):
    run_pipeline(video, config, "cache-a", backend)
    cache = next((config.cache_dir / "transcripts").glob("*.json"))
    cache.write_text("{}")
    run_pipeline(video, config, "cache-b", backend)
    assert backend.calls == 2


def test_retry_transient_success(video, config, backend, monkeypatch):
    import ai_video_harness.pipeline as module

    original = module.probe
    attempts = []

    def flaky(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise ToolError("temporary failure")
        return original(*args)

    monkeypatch.setattr(module, "probe", flaky)
    state = run_pipeline(video, config, "transient", backend)
    assert state.status == Status.SUCCEEDED
    assert state.stages["metadata"].attempts == 2


def test_stage_budget_failure_persisted(video, config, backend):
    config = config.model_copy(update={"command_timeout_seconds": 0.00001, "max_attempts": 1})
    with pytest.raises(ToolError, match="exceeded"):
        run_pipeline(video, config, "timeout", backend)
    state = read_state(config, "timeout")
    assert state.status == Status.FAILED
    assert state.stages["metadata"].status == Status.FAILED
