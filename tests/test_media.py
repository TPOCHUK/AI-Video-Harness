import json
import multiprocessing
import sys

import pytest

from ai_video_harness.media import ToolError, command, probe
from ai_video_harness.pipeline import local_transcript


def test_command_timeout_and_error():
    with pytest.raises(ToolError, match="exceeded"):
        command([sys.executable, "-c", "import time; time.sleep(5)"], 0.01)
    with pytest.raises(ToolError, match="exited 3"):
        command([sys.executable, "-c", "import sys; sys.exit(3)"], 10)


def test_probe_rejects_missing_stream_and_offset(tmp_path, config, monkeypatch):
    import ai_video_harness.media as module

    raw = {
        "format": {"start_time": "0", "duration": "3"},
        "streams": [{"index": 0, "codec_type": "video", "codec_name": "mpeg4", "start_time": "0"}],
    }
    monkeypatch.setattr(module, "command", lambda *args: json.dumps(raw))
    with pytest.raises(ValueError, match="video and audio"):
        probe(tmp_path / "input.mp4", "hash", config)
    raw["streams"].append(
        {"index": 1, "codec_type": "audio", "codec_name": "aac", "start_time": "1"}
    )
    with pytest.raises(ValueError, match="aligned stream starts"):
        probe(tmp_path / "input.mp4", "hash", config)


def test_asr_timeout_cleans_worker(tmp_path, config):
    before = {p.pid for p in multiprocessing.active_children()}
    with pytest.raises(TimeoutError, match="ASR exceeded"):
        local_transcript(config, tmp_path / "unused.wav", "hash", tmp_path, 0.001)
    assert {p.pid for p in multiprocessing.active_children()} == before
    assert not (tmp_path / "asr.partial.json").exists()
