"""Sequential state machine with durable artifacts and bounded retries."""

import hashlib
import json
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from . import media
from .asr import FasterWhisper, Transcriber
from .config import Settings
from .cuts import candidates, validate_transcript
from .models import (
    Artifact,
    CutCandidates,
    Metadata,
    PipelineState,
    Silences,
    StageRecord,
    Status,
    Transcript,
)
from .storage import digest, read, save


@contextmanager
def run_lock(directory: Path):
    """OS advisory locks release on process death; no stale-lock deletion needed."""
    with (directory / ".lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Run is already locked by another process") from exc
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def run(
    source: Path,
    root: Path,
    config: Settings,
    run_id: str | None = None,
    transcriber: Transcriber | None = None,
) -> Path:
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Source must be a file")
    run_id = run_id or uuid4().hex
    if not run_id or any(
        c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in run_id
    ):
        raise ValueError("Run ID may contain only ASCII letters, digits, - and _")
    directory = root.resolve() / run_id
    directory = directory.resolve()
    if source == directory or directory in source.parents:
        raise ValueError("Source must be outside the selected run directory")
    directory.mkdir(parents=True, exist_ok=True)
    with run_lock(directory):
        return _run(source, directory, config, run_id, transcriber or FasterWhisper())


def _run(source, directory, config, run_id, transcriber):
    source_hash = digest(source)
    tools = media.versions(config)
    tools["harness"] = version("ai-video-harness")
    tools["asr_backend"] = transcriber.identity
    if isinstance(transcriber, FasterWhisper):
        tools["faster-whisper"] = version("faster-whisper")
        tools["ctranslate2"] = version("ctranslate2")
        model_path = Path(config.model)
        if model_path.is_dir():
            fingerprint = hashlib.sha256()
            for path in sorted(model_path.rglob("*")):
                if path.is_file() and ".cache" not in path.parts:
                    fingerprint.update(str(path.relative_to(model_path)).encode())
                    fingerprint.update(digest(path).encode())
            tools["model_sha256"] = fingerprint.hexdigest()
    state_path = directory / "state.json"
    if state_path.exists():
        state = read(state_path, PipelineState)
        if (
            state.source_sha256 != source_hash
            or state.source_path != str(source)
            or state.config != config.model_dump()
            or state.tool_versions != tools
        ):
            raise ValueError("Source/config/tool identity changed; use a new run ID")
    else:
        state = PipelineState(
            run_id=run_id,
            source_path=str(source),
            source_sha256=source_hash,
            config=config.model_dump(),
            tool_versions=tools,
        )
    state.status = Status.RUNNING
    save(state_path, state)

    def event(stage, action, **fields):
        with (directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(
                    dict(
                        time=datetime.now(UTC).isoformat(),
                        run_id=run_id,
                        stage=stage,
                        event=action,
                        **fields,
                    )
                )
                + "\n"
            )

    def stage(name, inputs, filename, action, validate):
        target = directory / filename
        record = state.stages.setdefault(name, StageRecord())
        if record.status == Status.SUCCEEDED and record.inputs == inputs and record.outputs:
            if target.is_file() and digest(target) == record.outputs[0].sha256:
                try:
                    result = validate(target)
                except (ValueError, OSError):
                    pass
                else:
                    event(name, "cache_hit")
                    return result
        record.inputs = inputs
        record.outputs = []
        for _ in range(config.max_attempts):
            record.attempts += 1
            record.status = Status.RUNNING
            record.gate = "pending"
            record.error = None
            save(state_path, state)
            event(name, "started", attempt=record.attempts)
            started = time.monotonic()
            try:
                action(target)
                result = validate(target)
            except Exception as exc:
                record.elapsed_seconds += time.monotonic() - started
                record.status = Status.FAILED
                record.gate = "failed"
                record.error = f"{type(exc).__name__}: {exc}"
                save(state_path, state)
                event(name, "failed", error=record.error)
            else:
                record.elapsed_seconds += time.monotonic() - started
                record.status = Status.SUCCEEDED
                record.gate = "passed"
                record.outputs = [Artifact(path=filename, sha256=digest(target))]
                save(state_path, state)
                event(name, "succeeded", elapsed_seconds=record.elapsed_seconds)
                return result
        raise RuntimeError(f"Stage {name} failed: {record.error}")

    def dependencies(*names):
        return {n: state.stages[n].outputs[0].sha256 for n in names}

    try:
        metadata = stage(
            "metadata",
            {"source": source_hash},
            "metadata.json",
            lambda p: save(p, media.probe(source, config)),
            lambda p: read(p, Metadata),
        )
        audio = directory / "audio.wav"
        stage(
            "audio",
            dependencies("metadata"),
            "audio.wav",
            lambda p: media.extract(source, p, metadata, config),
            lambda p: media.validate_audio(p, metadata.duration),
        )
        silences = stage(
            "silences",
            dependencies("audio"),
            "silences.json",
            lambda p: save(p, media.detect(audio, metadata.duration, config)),
            lambda p: read(p, Silences),
        )

        def transcript_gate(path):
            transcript = read(path, Transcript)
            validate_transcript(transcript, metadata.duration)
            return transcript

        transcript = stage(
            "transcript",
            dependencies("audio"),
            "transcript.json",
            lambda p: save(p, transcriber.transcribe(audio, config)),
            transcript_gate,
        )
        stage(
            "candidates",
            dependencies("metadata", "silences", "transcript"),
            "cut_candidates.json",
            lambda p: save(
                p, candidates(str(source), source_hash, metadata, silences, transcript, config)
            ),
            lambda p: read(p, CutCandidates),
        )
        if digest(source) != source_hash:
            raise ValueError("Source changed during execution; discard this run")
        state.status = Status.SUCCEEDED
        event("pipeline", "succeeded")
    except BaseException:
        state.status = Status.FAILED
        event("pipeline", "failed")
        raise
    finally:
        save(state_path, state)
    return directory
