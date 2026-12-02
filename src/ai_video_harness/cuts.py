"""Conservative review proposals. No EDL execution or semantic deletion."""

from .config import Settings
from .models import CutCandidate, CutPlan, Metadata, SilenceReport, SourceMapping, Transcript


def propose_cuts(
    metadata: Metadata, silence: SilenceReport, transcript: Transcript, config: Settings
) -> CutPlan:
    candidates = []
    for interval in silence.intervals:
        start = round(interval.start + config.speech_padding_seconds, 6)
        end = round(min(interval.end, metadata.duration) - config.speech_padding_seconds, 6)
        if end - start < config.min_candidate_seconds:
            continue
        # Segment bounds protect words that ASR did not timestamp, too.
        if any(
            start < s.end + config.speech_padding_seconds
            and end > s.start - config.speech_padding_seconds
            for s in transcript.segments
        ):
            continue
        candidates.append(CutCandidate(start=start, end=end))
    return CutPlan(
        source_sha256=metadata.source_sha256,
        candidates=candidates,
        source_mapping=[
            SourceMapping(
                source_sha256=metadata.source_sha256,
                start=0,
                end=metadata.duration,
                output_start=0,
                output_end=metadata.duration,
            )
        ],
    )
