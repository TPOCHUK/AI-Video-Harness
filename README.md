# AI-Video-Harness — V0.1

Локальний фундамент knowledge-driven системи відеомонтажу. Концепція: [AI_VIDEO_HARNESS.md](AI_VIDEO_HARNESS.md); рішення: [ARCHITECTURE.md](ARCHITECTURE.md); розвиток: [ROADMAP.md](ROADMAP.md).

Реалізовано: **video → FFprobe metadata → mono PCM audio → silence detection → local faster-whisper → structured transcript → cut candidates**. Є стан запуску, контроль хешів, JSONL-події, validation gates, обмежені retries та resume. Відео не перезаписується, cuts не застосовуються. `succeeded` означає технічне завершення preprocessing; творчого схвалення немає, cut plan має `needs_review`.

## Встановлення

Python 3.11+; FFmpeg **і FFprobe** на PATH. Рекомендовано Python 3.11 або 3.12, CPU з підтримкою CTranslate2. Жодних платних API, Docker чи GPU не потрібно.

Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[asr,dev]'
ffmpeg -version
ffprobe -version
ai-video-harness /absolute/path/input.mp4 --model tiny --language uk --run-id demo
```

Windows 10, PowerShell (ці інструкції ще не перевірені на Windows):

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[asr,dev]"
ffmpeg -version
ffprobe -version
ai-video-harness "C:\Media\input.mp4" --model tiny --language uk --run-id demo
```

Встановіть Windows builds FFmpeg/FFprobe і додайте їхню `bin` до PATH. CTranslate2 може потребувати Microsoft Visual C++ Runtime. У разі обмежень PowerShell можна напряму запускати `.venv\Scripts\ai-video-harness.exe`.

`tiny` — багатомовна модель; `.en` моделі призначені лише для англійської. Перший запуск із назвою моделі завантажує публічні weights із Hugging Face; аудіо обробляється локально. Для offline використання попередньо завантажте CTranslate2 weights і передайте шлях:

```bash
python -c 'from faster_whisper.utils import download_model; download_model("tiny", output_dir="models/faster-whisper-tiny")'
ai-video-harness /absolute/path/input.mp4 --model models/faster-whisper-tiny --language uk --run-id offline-demo
```

CLI доступний також як `python -m ai_video_harness`. Без `--language` використовується autodetect. Команда повертає 0 при успіху, 1 при runtime-помилці; помилки аргументів — 2.

## Конфігурація й ресурси

```bash
ai-video-harness /absolute/path/input.mp4 --config config.example.json --run-id demo-config
```

Налаштування: defaults → JSON → змінні `HARNESS_RUNS_DIR`, `HARNESS_CACHE_DIR`, `HARNESS_FFMPEG`, `HARNESS_FFPROBE` → CLI `--model`/`--language`. `.env.example` — довідка; `.env` автоматично не читається. Відносні шляхи рахуються від робочої директорії, а не директорії конфігурації.

Default: CPU/int8, 2 threads, 1 worker, beam 1; VAD вимкнений, temperature 0, word timestamps увімкнені. ASR виконується в окремому процесі, після завершення пам'ять моделі звільняється. Default subprocess/ASR timeout 600 s, бюджет invocation 3600 s, максимум 2 спроби лише для FFmpeg/FFprobe tool errors/timeouts; backoff 0.5 s. ASR/schema/config помилки не повторюються автоматично. Для довгих відео збільшуйте timeouts у JSON.

8 GB RAM — ціль, а не виміряна гарантія: починайте з tiny/base та коротких файлів. Немає hard RAM/disk quota чи CPU/RSS profiler. WAV займає приблизно 115 MB/годину, додатково потрібне місце для weights. Немає автоматичного видалення run artifacts.

## Артефакти й відновлення

`runs/<run_id>/` містить:

- `config.json`, `state.json`: налаштування, status, inputs/outputs, SHA-256, gates, attempts, elapsed time; резервні counters tokens/cost дорівнюють нулю.
- `metadata.json`: вибрані перші video/audio streams, codecs, duration, timeline origin, source hash.
- `audio.wav`, `audio.json`: mono, 16 kHz, signed PCM16 та fingerprint.
- `silence.json`: знайдені FFmpeg паузи з порогом/тривалістю.
- `transcript.json`: сегменти й слова з таймкодами, language, backend, digest weights/runtime, audio hash.
- `cuts.json`: кандидати на тиші без перетину із сегментами ASR, padding, identity source/output mapping, порожні `applied_cuts`.
- `events.jsonl`: початок/кінець етапів, reuse, помилки й посилання на артефакти.

Повторіть **ту саму команду з тим самим `--run-id`** для resume. Без run ID створюється UUID. Джерело, конфігурація й локальна модель мають бути незмінними. Кожен артефакт перевіряється за SHA-256; після пошкодження відповідний етап і залежні перераховуються. Змінили конфігурацію/джерело — використайте новий run ID. Після оновлення коду рекомендований новий run ID; зміни алгоритму мають піднімати pipeline version/fingerprint.

Cross-run transcript cache використовується лише для **локальної директорії weights** або явного backend identity; ключ включає audio hash, weights/runtime digest і ASR settings. Для mutable remote alias (`tiny`) підтримується тільки resume того самого запуску. Пошкоджений/невалідний кеш перераховується. Кеш і run directory — довірене локальне сховище, а не захист від навмисної підміни даних.

`.lock` запобігає одночасному запису в один run. Після kill/аварії ОС перевірте, що старий процес і його ASR worker завершені, і лише тоді вручну видаліть `.lock` та повторіть команду. Не видаляйте lock активного запуску. Запис JSON атомарний; журнал JSONL може мати неповний останній рядок після аварії. Історія всіх версій артефактів не зберігається: manifest описує поточні результати.

## Перевірки

```bash
python -m pytest -q
ruff check src tests
ruff format --check src tests
HARNESS_TEST_MODEL="$PWD/models/faster-whisper-tiny" python -m pytest -q -m asr
```

Звичайні integration tests використовують справжні FFmpeg/FFprobe, синтетичне відео/тон і явно підставлений test ASR backend. Окремий opt-in ASR test використовує справжні weights на CPU й синтезоване `flite` англомовне мовлення; потрібен FFmpeg із цим фільтром. Тест не вимірює WER. Якщо інструменти/модель недоступні, відповідні тести явно `skipped`.

## Обмеження V0.1

- Немає semantic editing, EDL execution, експорту змонтованого відео, LLM, RAG, evaluator чи Remotion.
- Низька гучність та відсутність слів у ASR не доводять відсутності змісту; кожен cut вимагає перевірки людиною. Помилки ASR і hallucinations можливі; timestamp confidence не дорівнює точності стику.
- Вибираються перші audio/video streams; offset їх початків від container origin понад 50 ms відхиляється. Multi-track selection, timestamp discontinuities і складні edit lists не підтримуються. Source mapping використовує секунди від container origin, без frame-accurate EDL.
- Зберігаються слова з додатною тривалістю; zero-duration слова можуть залишатися лише в тексті сегмента. Сегменти з невалідними/несумісними таймкодами відхиляються gate.
- Підтверджено Linux; Windows 10, 8 GB RAM, довгі приватні записи та якість української мови ще не перевірені.
- Медіа, транскрипції, logs і шляхи у run artifacts можуть містити приватні дані. Вони ігноруються Git; перевіряйте staged files перед commit. Не кладіть приватний текст у довільні неігноровані файли.

Відтворювані правила cuts і fingerprint inputs підтримуються; побітова ідентичність ASR між різними CPU/версіями бібліотек не гарантується.
