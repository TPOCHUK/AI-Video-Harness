"""Deterministic external-tool operations; no shell interpolation or source writes."""

import json
import re
import subprocess
import wave
from pathlib import Path

from .config import Settings
from .models import Interval, Metadata, Silences


def command(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"{Path(args[0]).name} exited {result.returncode}: {result.stderr[-4000:]}"
        )
    return result


def versions(config: Settings) -> dict[str, str]:
    return {
        name: command([executable, "-version"], 30).stdout.splitlines()[0]
        for name, executable in [("ffmpeg", config.ffmpeg), ("ffprobe", config.ffprobe)]
    }


def probe(source: Path, config: Settings) -> Metadata:
    raw = json.loads(
        command(
            [
                config.ffprobe,
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(source),
            ],
            config.command_timeout_seconds,
        ).stdout
    )
    audio = next((s for s in raw["streams"] if s["codec_type"] == "audio"), None)
    video = next(
        (
            s
            for s in raw["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if audio is None or video is None:
        raise ValueError("Input must contain both video and audio")
    offset = float(audio.get("start_time", 0)) - float(raw["format"].get("start_time", 0))
    # Avoid silently producing incorrect mapping for delayed/negative audio in V0.1.
    if abs(offset) > 0.001:
        raise ValueError("Audio/video start offset exceeds 1 ms; normalize a copy before V0.1")
    return Metadata(
        duration=float(raw["format"]["duration"]),
        audio_stream=audio["index"],
        video_stream=video["index"],
        audio_offset=offset,
        ffprobe=raw,
    )


def extract(source: Path, target: Path, metadata: Metadata, config: Settings) -> None:
    command(
        [
            config.ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            f"0:{metadata.audio_stream}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            "-threads",
            str(config.threads),
            str(target),
        ],
        config.command_timeout_seconds,
    )
    validate_audio(target, metadata.duration)


def validate_audio(path: Path, duration: float) -> None:
    with wave.open(str(path), "rb") as audio:
        actual = audio.getnframes() / audio.getframerate()
        if (audio.getnchannels(), audio.getframerate(), audio.getsampwidth()) != (1, 16000, 2):
            raise ValueError("Expected mono 16kHz PCM16 audio")
        if abs(actual - duration) > max(0.25, duration * 0.01):
            raise ValueError("Audio duration differs from source; mapping cannot be trusted")


def parse_silences(log: str, duration: float) -> Silences:
    intervals = []
    start = None
    for match in re.finditer(r"silence_(start|end):\s*(-?[\d.]+)", log):
        value = max(0, min(duration, float(match[2])))
        if match[1] == "start":
            start = value
        elif start is not None:
            if value > start:
                intervals.append(Interval(start=start, end=value))
            start = None
    if start is not None and start < duration:
        intervals.append(Interval(start=start, end=duration))
    return Silences(intervals=intervals)


def detect(audio: Path, duration: float, config: Settings) -> Silences:
    result = command(
        [
            config.ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-i",
            str(audio),
            "-af",
            f"silencedetect=noise={config.silence_db}dB:d={config.silence_min_seconds}",
            "-f",
            "null",
            "-",
        ],
        config.command_timeout_seconds,
    )
    return parse_silences(result.stderr, duration)
