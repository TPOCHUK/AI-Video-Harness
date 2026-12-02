# Перевірка V0.1 — 2026-12-02

Середовище: Codex Cloud Linux, Python 3.12.14, FFmpeg/FFprobe 7.1.5. Залежності тестового запуску: Pydantic 2.14.4, faster-whisper 1.2.1, CTranslate2 4.9.1, PyAV 19.0.2, pytest 9.2.0.

## Фактичні результати

- `python -m pytest -q`: **20 passed, 1 skipped**. Пропущено opt-in actual ASR smoke test без `HARNESS_TEST_MODEL`.
- `ruff check src tests`: passed.
- `ruff format --check src tests`: passed.
- `ai-video-harness --help`: passed; editable installation і CLI entry point доступні.
- `git diff --check`: passed.

Integration tests запускають справжні FFmpeg/FFprobe на згенерованому відео з тоном/тишею. Перевірено metadata, extraction, silence detection, transcript contract із явним fake backend, cut candidates, source identity mapping, незмінність original SHA-256, resume, cross-run cache, corrupt cache/artifact recovery, failure state, downstream invalidation, retry success/exhaustion, subprocess/ASR worker timeout cleanup. Fake backend **не перевіряє Whisper**.

## Неперевірене / блокування

Реальний CPU Whisper smoke test реалізовано у `tests/test_local_asr.py`, але поки не виконано успішно: завантаження публічних tiny weights через Hugging Face перенаправляється на `us.aws.cdn.hf.co`, який повертає proxy HTTP 403 у поточній мережевій політиці. Config/tokenizer/vocabulary завантажилися; model.bin недоступний. Перша спроба завантаження також показала read-only cache поза workspace; повторення виконувалось із HF_HOME у workspace. У CLI model cache явно спрямований до configured cache directory.

Для повторення після надання доступу до weights:

```bash
HF_HOME="$PWD/cache/huggingface" HF_HUB_DISABLE_XET=1 python -c 'from faster_whisper.utils import download_model; download_model("tiny", output_dir="models/faster-whisper-tiny")'
HARNESS_TEST_MODEL="$PWD/models/faster-whisper-tiny" python -m pytest -q -m asr
```

Не заявляється успішний повний CLI pipeline зі справжнім Whisper до такого запуску. Немає результатів Windows 10 / 8 GB, WER/українського benchmark, довготривалого resource profiling чи творчої оцінки cuts. Всі тестові медіа синтетичні, створені у тимчасових директоріях; вони, weights та artifacts не входять до Git.
