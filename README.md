# AI-Video-Harness · V0.1

Локальний фундамент knowledge-driven системи монтажу Talking Head Reels.
Концепція: [AI_VIDEO_HARNESS.md](AI_VIDEO_HARNESS.md). Поточна реалізація:

**Video → FFprobe → mono PCM audio → silence detection → local faster-whisper → timestamped JSON transcript → cut candidates.**

V0.1 не монтує й не рендерить відео. Кандидати — акустичні паузи для ручного
прослуховування, а не рекомендація видалити смисловий фрагмент. Джерело не змінюється.

## Встановлення

Python 3.11+ (хмарна перевірка: Linux, Python 3.12.14), FFmpeg і FFprobe на PATH.
Медіа обробляються локально, платних API немає. Перший запуск моделі за короткою
назвою завантажує її ваги з Hugging Face; аудіо туди не передається.

Linux:

```sh
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev,asr]'
.venv/bin/ai-video-harness --help
ffmpeg -version
ffprobe -version
```

Windows 10, PowerShell (планова платформа; фактичної Windows-перевірки ще немає):

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,asr]'
.\.venv\Scripts\ai-video-harness.exe --help
ffmpeg -version
ffprobe -version
```

FFmpeg для Windows встановіть із джерела, на яке посилається ffmpeg.org, та додайте
`bin` до PATH або задайте абсолютні `ffmpeg`/`ffprobe` у TOML. Не вимикайте перевірку
TLS чи checksum під час встановлення. Для 8 GB RAM починайте з `tiny`, CPU int8,
двох потоків; важкі етапи виконуються послідовно. Це цільовий профіль, не виміряна
гарантія пікової пам'яті. Сучасні бінарні ASR-залежності вимагають сумісного x86-64 CPU.

У поточній Cloud-машині venv: `/workspace/venvs/ai-video-harness`.
Залежності описані в `pyproject.toml`; це сумісні діапазони, не повний lockfile.
Перевірено встановлення Pydantic 2.14.4, faster-whisper 1.2.1, CTranslate2 4.9.1,
pytest 9.2.0 та FFmpeg 7.1.5. Native ASR-залежності на Windows потребують окремої перевірки.

## Запуск і відновлення

```sh
# За потреби відредагуйте config.example.toml або створіть власний TOML.
ai-video-harness media/input.mp4 --config config.example.toml --run-id sample
# Та сама команда перевіряє кеш і відновлює незавершені/пошкоджені етапи.
ai-video-harness media/input.mp4 --config config.example.toml --run-id sample
```

Без `--run-id` генерується UUID. `--runs` задає каталог артефактів (типово `runs`).
Без конфігурації мова визначається автоматично; приклад TOML задає українську.
`.env.example` — пояснення локальних даних; dotenv автоматично не читається.
Помилка CLI повертає exit code 1, успіх — 0.

Для offline-режиму завантажте сумісну CTranslate2 модель заздалегідь:

```sh
python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-tiny', local_dir='models/whisper-tiny', allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.txt'])"
```

Задайте `model = "models/whisper-tiny"` в TOML. Шлях відносний до поточного каталогу,
а не до TOML. Для відтворення зберігайте конкретну ревізію моделі; локальні файли
моделі хешуються в стані запуску. Коротка назва `tiny` зручна для старту, але upstream
модель може змінитися; для надійних експериментів використовуйте незмінний local model.

У цьому Cloud-середовищі завантаження отримало proxy `403`: реальний ASR не перевірено.
У чернетку налаштувань додано `huggingface.co`, `cas-bridge.xethub.hf.co`,
`cas-server.xethub.hf.co`, `transfer.xethub.hf.co`; доступ після публікації треба повторно
перевірити. Збереження чернетки не застосовує мережеву політику до поточної машини.

## Артефакти

Кожен `runs/<run-id>/` містить:

| Файл | Призначення |
|---|---|
| `state.json` | Run ID, SHA-256 джерела, конфігурація, версії, стани, спроби, час, входи/виходи, validation gates |
| `events.jsonl` | Події початку, успіху, помилки й cache hit, UTC |
| `metadata.json` | Структуровані метадані + оригінальна відповідь FFprobe |
| `audio.wav` | Перший аудіопотік: mono, 16 kHz, PCM16 |
| `silences.json` | Акустичні інтервали тиші |
| `transcript.json` | Текст, мова, модель, сегменти й слова з таймкодами та confidence слів |
| `cut_candidates.json` | Непогоджені кандидати, source hash/stream/time і identity mapping всього відео |

Таймкоди — секунди від початку джерела; навмисний зсув початку аудіо понад 1 ms
відхиляється, як і розбіжність тривалостей аудіо/відео понад max(250 ms, 1%).
V0.1 не підтримує складні edit lists та довільну синхронізацію кількох потоків.
Перші video/audio потоки вибираються явно; автоматичного вибору іншої мови немає.

Кеш лише в межах run ID. Зміна джерела, конфігурації, інструментів або локальної
моделі вимагає нового ID. Хеші артефактів та контракти перевіряються перед повторним
використанням; залежні етапи враховують хеші входів. JSON замінюється атомарно.
Після kill/power loss запуск можна повторити; OS-lock звільняється після завершення
процесу. Пошкоджений `state.json` потребує нового run ID, автоматичної міграції немає.
Run не переноситься між різними шляхами/ОС для resume. Не змінюйте вхід під час роботи.

## Тести

```sh
python -m pytest -q
ruff check src tests
ruff format --check src tests
# Опційна справжня ASR-перевірка: локальна модель + espeak + FFmpeg
AVH_TEST_MODEL=/absolute/path/to/model python -m pytest -q -m asr
```

Основні integration-тести створюють синтетичне відео з тоном і тишею та використовують
явний тестовий ASR backend через Python API. CLI навмисно не має fake-backend режиму.
Ці тести перевіряють оркестрацію, але не доводять якість розпізнавання.
Опційний ASR-тест синтезує публічну тестову фразу, перевіряє слова, таймкоди й кеш;
за відсутності моделі/espeak він пропускається. Результати: [VALIDATION.md](VALIDATION.md).

## Обмеження і приватність

- Немає semantic editing, EDL експорту, LLM, RAG, агента, renderer чи evaluator.
- ASR може помилятися, галюцинувати на тиші й неточно ставити таймкоди. Нульові за
  тривалістю сегменти/слова backend пропускає; потрібна слухова перевірка перед монтажем.
- Порожній transcript допустимий для тиші, але не підтверджує відсутність мовлення.
- FFmpeg-команди мають timeout; локальна ASR не має примусового timeout чи RAM-ліміту.
  Зупинка процесу й повторний запуск збережуть уже завершені етапи.
- Повторні спроби негайні, максимум 1–3 на етап за один виклик; немає network backoff.
- Пам'ять ОС, токени й API-витрати не вимірюються. `null` у token/cost означає
  «не виміряно / не застосовується», не оцінку нульової вартості майбутнього LLM.
- Приватні медіа, моделі, транскрипти та логи залишайте в ignored каталогах. Логи
  помилок можуть містити локальні шляхи; не публікуйте їх без перевірки.

Архітектура: [ARCHITECTURE.md](ARCHITECTURE.md). Наступні версії: [ROADMAP.md](ROADMAP.md).
