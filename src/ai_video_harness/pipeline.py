"""Sequential state machine with validated artifact reuse and bounded retries."""

import json
import logging
import multiprocessing
import re
import time
from pathlib import Path
from uuid import uuid4

from .artifacts import digest, json_digest, reference, run_lock, verified, write_json
from .asr import (
    FasterWhisperBackend,
    SpeechBackend,
    local_model_identity,
    runtime_versions,
)
from .config import Settings
from .cuts import propose_cuts
from .media import ToolError, detect_silence, extract_audio, probe
from .models import (
    AudioArtifact,
    CutPlan,
    GateResult,
    Metadata,
    PipelineState,
    SilenceReport,
    StageInput,
    StageOutput,
    StageRecord,
    Status,
    Transcript,
)

log = logging.getLogger(__name__)
STAGES = {
    "metadata": Metadata,
    "audio": AudioArtifact,
    "silence": SilenceReport,
    "transcript": Transcript,
    "cuts": CutPlan,
}


def _asr_worker(config: dict, audio: str, audio_hash: str, output: str):
    """Spawned process bounds model download/inference time and releases model RAM."""
    backend = FasterWhisperBackend(Settings.model_validate(config))
    write_json(Path(output), backend.transcribe(Path(audio), audio_hash))


def local_transcript(
    config: Settings, audio: Path, audio_hash: str, root: Path, timeout: float
) -> Transcript:
    # Identity resolution (including potential download) runs inside the same timeout.
    result = root / "asr.partial.json"
    result.unlink(missing_ok=True)
    process = multiprocessing.get_context("spawn").Process(
        target=_asr_worker,
        args=(config.model_dump(mode="json"), str(audio), audio_hash, str(result)),
    )
    process.start()
    try:
        process.join(timeout)
        if process.is_alive():
            raise TimeoutError(f"Local ASR exceeded {timeout:.1f}s")
        if process.exitcode != 0:
            raise RuntimeError(f"Local ASR worker failed (exit {process.exitcode}); see stderr")
        return Transcript.model_validate_json(result.read_text(encoding="utf-8"))
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
        process.close()
        result.unlink(missing_ok=True)


def validate_transcript(transcript: Transcript, audio: AudioArtifact):
    if transcript.audio_sha256 != audio.sha256:
        raise ValueError("Transcript audio fingerprint mismatch")
    if any(s.end > audio.duration + 0.05 for s in transcript.segments):
        raise ValueError("Transcript exceeds audio duration")


def run_pipeline(
    source: Path, config: Settings, run_id: str | None = None, backend: SpeechBackend | None = None
) -> PipelineState:
    started = time.monotonic()
    source = source.resolve(strict=True)
    run_id = run_id or uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id):
        raise ValueError("run_id must be 1–80 ASCII letters, digits, underscores or hyphens")
    root = config.runs_dir.resolve() / run_id
    source_hash = digest(source)
    model_path = Path(config.model).expanduser()
    model_identity = (
        backend.identity()
        if backend
        else local_model_identity(model_path)
        if model_path.is_dir()
        else None
    )
    config_hash = json_digest(
        {
            "settings": config.model_dump(mode="json"),
            "model_identity": model_identity,
            "runtime": runtime_versions(),
            "pipeline": "0.1.0",
        }
    )
    with run_lock(root):
        state_path = root / "state.json"
        if state_path.exists():
            state = PipelineState.model_validate_json(state_path.read_text(encoding="utf-8"))
            if (state.source_sha256, state.config_sha256, state.source) != (
                source_hash,
                config_hash,
                str(source),
            ):
                raise ValueError(
                    "Resume requires unchanged source and configuration; use a new run ID"
                )
        else:
            state = PipelineState(
                run_id=run_id,
                source=str(source),
                source_sha256=source_hash,
                config_sha256=config_hash,
            )
        state.status = Status.RUNNING
        write_json(root / "config.json", config)
        write_json(state_path, state)

        def event(name, **fields):
            record = {"timestamp": time.time(), "run_id": run_id, "event": name, **fields}
            with (root / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            log.info("%s: %s", run_id, name)

        def remaining():
            seconds = config.max_run_seconds - (time.monotonic() - started)
            if seconds <= 0:
                raise TimeoutError("Run time budget exceeded")
            return seconds

        values = {}
        upstream = []
        invalidated = False
        event("run_started")
        try:
            for name, schema in STAGES.items():
                remaining()
                record = state.stages.setdefault(name, StageRecord())
                inputs = StageInput(
                    source_sha256=source_hash, config_sha256=config_hash, artifacts=list(upstream)
                )
                if (
                    not invalidated
                    and record.status == Status.SUCCEEDED
                    and record.inputs == inputs
                    and record.outputs
                    and record.outputs.artifacts
                    and record.outputs.gates
                    and all(g.verdict == "passed" for g in record.outputs.gates)
                    and all(verified(a, root) for a in record.outputs.artifacts)
                ):
                    try:
                        value = schema.model_validate_json(
                            (root / f"{name}.json").read_text(encoding="utf-8")
                        )
                    except (ValueError, OSError):
                        pass
                    else:
                        values[name] = value
                        record.reused = True
                        upstream.extend(record.outputs.artifacts)
                        event("stage_reused", stage=name)
                        continue
                invalidated = True
                # Invalidate stale downstream successes before any new work can fail.
                for downstream in list(STAGES)[list(STAGES).index(name) :]:
                    stale = state.stages.setdefault(downstream, StageRecord())
                    stale.status = Status.PENDING
                    stale.outputs = None
                    stale.reused = False
                record.inputs = inputs
                record.outputs = None
                record.reused = False
                for attempt in range(config.max_attempts):
                    record.attempts += 1
                    record.status = Status.RUNNING
                    record.error = None
                    write_json(state_path, state)
                    event("stage_started", stage=name, attempt=record.attempts)
                    stage_start = time.monotonic()
                    try:
                        # Each subprocess is bounded by both stage and remaining run budget.
                        stage_config = config.model_copy(
                            update={
                                "command_timeout_seconds": min(
                                    config.command_timeout_seconds, remaining()
                                )
                            }
                        )
                        if name == "metadata":
                            value = probe(source, source_hash, stage_config)
                        elif name == "audio":
                            value = extract_audio(
                                source, root / "audio.wav", values["metadata"], stage_config
                            )
                        elif name == "silence":
                            value = detect_silence(
                                root / "audio.wav", values["audio"].duration, stage_config
                            )
                        elif name == "transcript":
                            value = _transcribe(
                                root,
                                config,
                                values["audio"],
                                backend,
                                min(config.command_timeout_seconds, remaining()),
                            )
                        else:
                            value = propose_cuts(
                                values["metadata"], values["silence"], values["transcript"], config
                            )
                        remaining()
                        value = schema.model_validate(value.model_dump())
                        if name == "audio" and value.duration > values["metadata"].duration + 0.1:
                            raise ValueError("Extracted audio exceeds source duration")
                        if name == "transcript":
                            validate_transcript(value, values["audio"])
                        if name == "cuts" and any(
                            c.end > values["metadata"].duration for c in value.candidates
                        ):
                            raise ValueError("Candidate exceeds source duration")
                        path = root / f"{name}.json"
                        write_json(path, value)
                        artifacts = [reference(path, root)]
                        if name == "audio":
                            artifacts.append(reference(root / "audio.wav", root))
                        record.outputs = StageOutput(
                            artifacts=artifacts,
                            gates=[
                                GateResult(
                                    criterion=f"{name}_schema_and_bounds",
                                    verdict="passed",
                                    evidence=f"{name}.json sha256={artifacts[0].sha256}",
                                )
                            ],
                        )
                        record.status = Status.SUCCEEDED
                        values[name] = value
                        upstream.extend(artifacts)
                        event(
                            "stage_succeeded",
                            stage=name,
                            artifacts=[a.model_dump() for a in artifacts],
                        )
                        break
                    except Exception as exc:
                        record.status = Status.FAILED
                        record.error = f"{type(exc).__name__}: {exc}"
                        record.outputs = StageOutput(
                            artifacts=[],
                            gates=[
                                GateResult(
                                    criterion=f"{name}_schema_and_bounds",
                                    verdict="failed",
                                    evidence=record.error,
                                )
                            ],
                        )
                        event("stage_failed", stage=name, error=record.error)
                        # Retry tool timeouts/failures only; schema/config errors need correction.
                        if not isinstance(exc, ToolError) or attempt + 1 == config.max_attempts:
                            raise
                        time.sleep(min(config.retry_delay_seconds, remaining()))
                    finally:
                        record.usage.elapsed_seconds += time.monotonic() - stage_start
                        write_json(state_path, state)
            if digest(source) != source_hash:
                raise ValueError("Source changed during run; artifacts must not be used")
            state.status = Status.SUCCEEDED
            event("run_succeeded")
        except BaseException:
            state.status = Status.FAILED
            event("run_failed")
            raise
        finally:
            state.usage.elapsed_seconds += time.monotonic() - started
            write_json(state_path, state)
    return state


def _transcribe(
    root: Path,
    config: Settings,
    audio: AudioArtifact,
    backend: SpeechBackend | None,
    timeout: float,
) -> Transcript:
    # Cross-run cache only for explicit, immutable local model directories. Remote aliases
    # may change: use per-run resume, or point model at downloaded weights for cross-run reuse.
    model_path = Path(config.model).expanduser()
    identity = backend.identity() if backend else None
    if identity is None and model_path.is_dir():
        identity = local_model_identity(model_path)
    key = json_digest(
        {
            "audio": audio.sha256,
            "identity": identity,
            "language": config.language,
            "beam_size": config.beam_size,
            "cpu_threads": config.cpu_threads,
            "pipeline": "0.1.0",
        }
    )
    cache = config.cache_dir.resolve() / "transcripts" / f"{key}.json"
    if identity is not None and cache.exists():
        try:
            transcript = Transcript.model_validate_json(cache.read_text(encoding="utf-8"))
            validate_transcript(transcript, audio)
            if transcript.model_identity != identity:
                raise ValueError("Transcript cache model identity mismatch")
            return transcript
        except (ValueError, OSError):
            log.warning("Invalid transcript cache; recomputing %s", cache.name)
    transcript = (
        backend.transcribe(root / "audio.wav", audio.sha256)
        if backend
        else local_transcript(config, root / "audio.wav", audio.sha256, root, timeout)
    )
    validate_transcript(transcript, audio)
    if identity is not None and transcript.model_identity != identity:
        raise ValueError("ASR returned unexpected model identity")
    if identity is not None:
        write_json(cache, transcript)
    return transcript
