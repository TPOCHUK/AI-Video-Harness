"""Deterministic FFmpeg operations; subprocess argv never goes through a shell."""

import json
import re
import subprocess
import wave
from pathlib import Path

from .artifacts import digest
from .config import Settings
from .models import AudioArtifact, Interval, Metadata, SilenceReport


class ToolError(RuntimeError):
    pass


def command(args: list[str], timeout: float) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"{args[0]} exceeded {timeout}s") from exc
    if result.returncode:
        raise ToolError(f"{args[0]} exited {result.returncode}: {result.stderr[-4000:]}")
    return result.stdout + result.stderr


def probe(source: Path, source_hash: str, config: Settings) -> Metadata:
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
        )
    )
    video = next(
        (
            s
            for s in raw["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in raw["streams"] if s["codec_type"] == "audio"), None)
    if video is None or audio is None:
        raise ValueError("Input must have video and audio streams")
    origin = float(raw["format"].get("start_time", 0))
    if any(abs(float(s.get("start_time", origin)) - origin) > 0.05 for s in (video, audio)):
        raise ValueError(
            "V0.1 requires aligned stream starts (within 50ms); normalize a copy first"
        )
    return Metadata(
        source_sha256=source_hash,
        duration=float(raw["format"]["duration"]),
        video_stream=video["index"],
        audio_stream=audio["index"],
        video_codec=video["codec_name"],
        audio_codec=audio["codec_name"],
        timeline_origin=origin,
    )


def extract_audio(
    source: Path, output: Path, metadata: Metadata, config: Settings
) -> AudioArtifact:
    temporary = output.with_suffix(".partial.wav")
    try:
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
                str(config.cpu_threads),
                str(temporary),
            ],
            config.command_timeout_seconds,
        )
        with wave.open(str(temporary), "rb") as audio:
            if audio.getnchannels() != 1 or audio.getframerate() != 16000:
                raise ValueError("Invalid extracted audio format")
            duration = audio.getnframes() / audio.getframerate()
        artifact = AudioArtifact(path=output.name, sha256=digest(temporary), duration=duration)
        temporary.replace(output)
        return artifact
    finally:
        temporary.unlink(missing_ok=True)


def parse_silence(log: str, duration: float) -> list[Interval]:
    intervals = []
    start = None
    for kind, value in re.findall(r"silence_(start|end):\s*(-?\d+(?:\.\d+)?)", log):
        timestamp = min(duration, max(0, float(value)))
        if kind == "start":
            start = timestamp
        elif start is not None:
            if timestamp > start:
                intervals.append(Interval(start=start, end=timestamp))
            start = None
    if start is not None and duration > start:
        intervals.append(Interval(start=start, end=duration))
    return intervals


def detect_silence(audio: Path, duration: float, config: Settings) -> SilenceReport:
    log = command(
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
    return SilenceReport(
        duration=duration,
        threshold_db=config.silence_db,
        min_seconds=config.silence_min_seconds,
        intervals=parse_silence(log, duration),
    )
