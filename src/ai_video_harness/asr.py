"""Replaceable local ASR boundary. No paid API or LLM dependency."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Protocol

from .artifacts import digest, json_digest
from .config import Settings
from .models import Segment, Transcript, Word


def runtime_versions() -> dict[str, str]:
    result = {}
    for package in ("faster-whisper", "ctranslate2", "av"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = "not-installed"
    return result


def local_model_identity(path: Path) -> str:
    files = {
        p.relative_to(path).as_posix(): digest(p)
        for p in sorted(path.rglob("*"))
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(path).parts)
    }
    return json_digest({"weights": files, "runtime": runtime_versions()})


class SpeechBackend(Protocol):
    def identity(self) -> str: ...

    def transcribe(self, audio: Path, audio_sha256: str) -> Transcript: ...


class FasterWhisperBackend:
    def __init__(self, config: Settings):
        self.config = config
        self._path: str | None = None
        self._identity: str | None = None

    def identity(self) -> str:
        if self._identity is None:
            try:
                from faster_whisper.utils import download_model
            except ImportError as exc:
                raise RuntimeError('Install ASR dependency: pip install -e ".[asr]"') from exc
            model = Path(self.config.model).expanduser()
            self._path = (
                str(model.resolve())
                if model.is_dir()
                else download_model(
                    self.config.model, cache_dir=str(self.config.cache_dir.resolve() / "models")
                )
            )
            self._identity = local_model_identity(Path(self._path))
        return self._identity

    def transcribe(self, audio: Path, audio_sha256: str) -> Transcript:
        identity = self.identity()
        from faster_whisper import WhisperModel

        model = WhisperModel(
            self._path,
            device="cpu",
            compute_type="int8",
            cpu_threads=self.config.cpu_threads,
            num_workers=1,
        )
        segments, info = model.transcribe(
            str(audio),
            language=self.config.language,
            beam_size=self.config.beam_size,
            word_timestamps=True,
            vad_filter=False,
            condition_on_previous_text=False,
            temperature=0,
        )
        result = Transcript(
            language=info.language,
            backend="faster-whisper",
            model_identity=identity,
            audio_sha256=audio_sha256,
            segments=[
                Segment(
                    start=s.start,
                    end=s.end,
                    text=s.text,
                    words=[
                        Word(start=w.start, end=w.end, text=w.word, probability=w.probability)
                        for w in (s.words or [])
                        if w.end > w.start
                    ],
                )
                for s in segments
                if s.end > s.start
            ],
        )
        del model
        return result
