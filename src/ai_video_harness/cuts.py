from .config import Settings
from .models import Candidate, CutCandidates, Interval, Metadata, Silences, Transcript


def validate_transcript(transcript: Transcript, duration: float) -> None:
    previous = 0.0
    for segment in transcript.segments:
        if segment.start < previous or segment.end > duration + 0.1:
            raise ValueError("Transcript segment outside ordered source timeline")
        previous = segment.end
        word_end = segment.start
        for word in segment.words:
            if (
                word.start < word_end - 0.01
                or word.start < segment.start - 0.01
                or word.end > segment.end + 0.01
            ):
                raise ValueError("Word outside segment or out of order")
            word_end = word.end


def candidates(
    source: str,
    sha: str,
    metadata: Metadata,
    silences: Silences,
    transcript: Transcript,
    config: Settings,
) -> CutCandidates:
    output = []
    for silence in silences.intervals:
        start = silence.start + config.pause_padding_seconds
        end = min(silence.end, metadata.duration) - config.pause_padding_seconds
        # ASR is not proof of clean cuts. Reject intervals intersecting any speech segment;
        # the remaining candidates still need human listening/review.
        if end <= start or any(s.start < end and s.end > start for s in transcript.segments):
            continue
        output.append(
            Candidate(start=start, end=end, source_sha256=sha, source_stream=metadata.audio_stream)
        )
    return CutCandidates(
        source_path=source,
        source_sha256=sha,
        duration=metadata.duration,
        candidates=output,
        mapping=[Interval(start=0, end=metadata.duration)],
    )
