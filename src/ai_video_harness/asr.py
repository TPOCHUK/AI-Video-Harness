"""Replaceable local inference boundary. No LLM or remote transcription service."""

from pathlib import Path
from typing import Protocol

from .config import Settings
from .models import Segment, Transcript, Word


class Transcriber(Protocol):
    identity: str

    def transcribe(self, audio: Path, config: Settings) -> Transcript: ...


class FasterWhisper:
    identity = "faster-whisper-cpu-int8-v1"

    def transcribe(self, audio: Path, config: Settings) -> Transcript:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("Install ASR dependencies: pip install -e '.[asr]'") from exc
        model = WhisperModel(
            config.model,
            device="cpu",
            compute_type="int8",
            cpu_threads=config.threads,
            num_workers=1,
        )
        segments, info = model.transcribe(
            str(audio),
            language=config.language,
            word_timestamps=True,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        return Transcript(
            backend=self.identity,
            model=config.model,
            language=info.language,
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
