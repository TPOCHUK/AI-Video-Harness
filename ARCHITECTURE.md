# Архітектура V0.1

Основа — `AI_VIDEO_HARNESS.md`. V0.1 реалізує лише preprocessing та мінімальну оркестрацію. Концептуальний план не є свідченням реалізації наступних версій.

## Межі модулів

```text
src/ai_video_harness/
  cli.py          argparse, logging, config, exit codes
  config.py       Pydantic Settings + JSON/env
  models.py       versioned state, stage, artifact, media contracts
  artifacts.py    atomic JSON, SHA-256, exclusive run lock
  media.py        FFprobe, WAV extraction, silence detection
  asr.py          SpeechBackend protocol + local faster-whisper adapter
  cuts.py         deterministic review proposals, identity mapping
  pipeline.py     sequential stages, gates, cache, timeout, retry, resume
```

Поточний DAG лінійний: metadata → audio → silence → transcript → cuts. Тиша може бути визначена до ASR, але cut proposals створюються після транскрипції. Немає LLM-операцій у V0.1. `SpeechBackend` — межа заміни локального ASR; тести передають fake реалізацію явно, CLI завжди використовує справжній local backend. FFmpeg tools налаштовуються шляхами, без shell interpolation. Розширена універсальна plugin framework поки не потрібна.

## Стан, контракти та gates

Кожен контракт має `schema_version=1`, забороняє невідомі поля й NaN/Infinity. `PipelineState` містить source/config fingerprints, run ID, status, stage records та usage. Статуси: pending → running → succeeded/failed. `needs_review` — окремий статус cut plan, а не технічного виконання.

`StageInput` фіксує source/config hash і refs усіх upstream artifacts; `StageOutput` — refs результатів та gates з evidence. Gate виконує реальну Pydantic-перевірку, перевірку наявності audio/video, формату WAV, timestamp bounds/порядку, audio fingerprint транскрипції й меж candidates. Evidence містить artifact hash; failure — реальне повідомлення помилки. Це технічні перевірки, не оцінка якості контенту. Порожня транскрипція допустима, наприклад для відео без мовлення; вона не означає, що тишу можна автоматично видалити.

Успішний resume вимагає однакових fingerprints і перевірених outputs. Перший зіпсований/незавершений етап робить залежні етапи pending до початку повторної роботи. Commit JSON атомарний через replace у тій самій директорії; WAV спочатку пишеться у temporary файл. SHA-256 оригіналу перевіряється до й після pipeline. Original path використовується лише для читання. Контракти міграцій поки немає: несумісний schema version — явна помилка.

## Кеш та ідентичність

ASR cache адресований hash(audio + actual local weights/runtime + ASR decoding settings + pipeline version). Remote alias може змінюватися, тому cross-run cache для нього вимкнений. У transcript завжди записується digest фактично завантажених weights/runtime. Resume з alias свідомо зберігає результат першого запуску, без повторного завантаження/перевірки upstream remote alias. Для нового експерименту з weights — новий run ID або локальний immutable model path.

Run/config fingerprint включає settings, версії ASR runtime, локальні weights (якщо доступні) і pipeline version. Cache не включає unrelated cut thresholds. Інвалідація при зміні коду вимагає підняття pipeline version; поточні run artifacts не є довготривалим форматом experiment archive.

## Ресурси, помилки й спостережуваність

Виконання послідовне. ASR — CPU/int8, 1 worker, окремий spawned process. Timeout включає download/inference; subprocess termination звільняє ресурси. Звичайні media commands мають timeout. Run time budget перевіряється між етапами та обмежує timeout commands/ASR; hashing/JSON IO не перериваються посеред операції, тому це не жорсткий real-time deadline. Час і attempts накопичуються при resume. ASR timeout/config/schema errors потребують ручного повторного запуску; автоматичний retry дозволений лише для ToolError у межах налаштованого максимуму.

JSONL events та persisted stage state забезпечують діагностику. Token/cost counters зарезервовані й дорівнюють нулю: inference API немає. Немає hard memory/disk enforcement, telemetry export чи MLflow. Дві різні run directories можуть виконуватися одночасно, але для 8 GB рекомендовано один pipeline; cross-run resource scheduler поки відсутній.

## Подальші межі розширення (не реалізовані)

| Можливість | Майбутня відповідальність і контракт |
|---|---|
| Video/audio preprocessing | Чинний media adapter; додати VAD/normalization з явним mapping |
| Content Understanding | Model adapter → content analysis, докази з transcript timecodes |
| Script & Creative Direction | Concept/semantic beats до production, окремо від renderer |
| Design RAG / Explanation KB | Retrieval interface, provenance/review metadata, спочатку просте local storage |
| Media Retrieval | Asset manifest із ліцензіями, provenance і перевірками |
| Agent Orchestration | Розширити state machine явними переходами/гейтами; ролі не обов'язково агенти |
| Motion & Rendering | Renderer adapter → фактичні frames/video artifacts, Remotion пізніше |
| Independent Evaluation | Окремий контекст, evidence-based review, без пояснень автора |
| Technical Validation | Детерміновані перевірки timeline, media, render окремо від творчої оцінки |
| Evaluator–Optimizer | Маршрутизація дефектів, bounded revisions, needs_review при вичерпанні бюджету |
| Experience Memory | Версійовані позитивні/негативні cases зі статусом людського схвалення |
| Observability / resources | Usage із provider adapters, metrics CPU/RAM, budget enforcement за виміряною потребою |

Модельні виклики мають жити в adapters, повертати структуровані контракти та usage; детерміновані функції не повинні імпортувати provider SDK. Нові модулі створюються лише разом із працюючою реалізацією.

## Зафіксовані компроміси

1. Файли + JSON замість БД: прозоро, portable, достатньо для одного локального pipeline. Lock після crash потребує ручної перевірки процесів.
2. faster-whisper замість PyTorch Whisper: CPU/int8 і невеликий API; CTranslate2 wheels та підтримку Windows ще треба перевірити. `whisper.cpp` можна додати через `SpeechBackend`, не змінюючи cuts.
3. Identity mapping і кандидати замість destructive cut: silence/ASR не доводять смислову зайвість.
4. Fail closed для несумісних stream starts: повноцінна timestamp normalization потребує окремих fixtures і mapping у V0.2.
5. Без перенесення неперевірених Baseline 3 assets: checkout Baseline 3 у цьому workspace відсутній. Реалізація V0.1 незалежна.
