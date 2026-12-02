# Перевірка V0.1

Виконано в Cloud Linux 2026-12-02. Python 3.12.14, FFmpeg/FFprobe 7.1.5,
Pydantic 2.14.4, faster-whisper 1.2.1, CTranslate2 4.9.1, pytest 9.2.0.

| Команда / перевірка | Фактичний результат |
|---|---|
| `pip install -e '.[dev,asr]'` в окремому venv | Успіх, включно з native ASR dependencies |
| `python -m pytest -q -ra` | **11 passed, 1 skipped**, 2.65 s |
| `ruff check src tests` | Успіх |
| `ruff format --check src tests` | Успіх, 11 файлів |
| `ai-video-harness --help` | Успіх |
| CLI на 2-секундному синтетичному MP4 з тишею | Metadata/audio/silences succeeded; transcript failed через proxy `403`, exit code 1 |
| `snapshot_download('Systran/faster-whisper-tiny', ...)` | Proxy `403 Forbidden`; ваги не отримано |

## Що доведено тестами

- Строгі Pydantic-контракти, часові діапазони, вкладені слова, параметри конфігурації.
- Акустичні інтервали на початку/кінці джерела, padding, відмова від кандидатів,
  які перетинають мовні сегменти; identity source mapping, requires_review/не approved.
- Синтетичний MP4 (колір + тон + тиша), реальні FFprobe та FFmpeg: extraction,
  silence detection, hashes, gates, state, транскрипт і кандидати з тестовим ASR.
- Cache hit без повторного ASR, виявлення/перебудова пошкодженого transcript artifact,
  відхилення змін конфігурації чи джерела, незмінність початкового відео.
- Дві невдалі ASR-спроби, заборона downstream, resume без повторного extraction.
- Video без audio відхиляється metadata gate; CLI повертає ненульовий код.
- CLI main проходить до candidates з явно ін'єктованим тестовим backend через Python API.
- OS-lock, перевірка Run ID, захист source усередині output run, timeout/nonzero subprocess.
- Контракт faster-whisper adapter: CPU/int8, word timestamps, конвертація segment/word
  (mock API моделі, не справжній inference).

## Що не перевірено

Опційний `test_local_whisper_on_synthetic_speech` **skipped**: немає локальної моделі
та espeak. Він потребує обох, створює синтетичне мовлення й перевіряє реальний ASR
та його кеш. Native пакети встановлені, але це не доводить, що модель розпізнає аудіо.

Повний CLI workflow зі справжньою моделлю, якість українського ASR/WER, Windows 10,
8 GB RAM/пікова пам'ять, великі файли, аварійне вимкнення живлення, perceptual quality
і природність стиків не перевірялись. Це не виміряні обіцянки.

## Наступна дія для повного ASR smoke test

У налаштуваннях Cloud переглянути й зберегти чернетку мережевого доступу, потім
опублікувати середовище. Додані домени перелічено в README; існуючий preset package
managers збережено. Публікація та новий task snapshot в цій перевірці не виконувались.
Повторити завантаження моделі, встановити espeak для опційного тесту або використати
власний дозволений синтетичний speech fixture. Запустити ASR-тест та CLI із локальним
шляхом моделі. Зміна TOML потребує нового Run ID. З незмінною конфігурацією можна
повторити `cloud-smoke` після відновлення доступу: завершені FFmpeg-етапи збережено.

Артефакти smoke залишені локально в ignored `runs/cloud-smoke`; синтетичний source —
`/tmp/avh-smoke/synthetic.mp4`. Ці файли тимчасові, не додаються до Git.
