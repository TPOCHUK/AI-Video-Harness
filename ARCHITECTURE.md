# Архітектура V0.1

Основне джерело напрямку — AI_VIDEO_HARNESS.md. Harness керує контрактами, станом і
доказами перевірок; кількість агентів не є ціллю. Зараз це один процес без сервера,
Docker, Redis, PostgreSQL, LangGraph чи зовнішніх API. Baseline 3 не надано в Cloud:
компоненти з нього не переносились і не оголошуються перевіреними.

## Реалізовані межі

```text
cli → Settings → pipeline.run
                  ├─ media.probe       → Metadata
                  ├─ media.extract     → validated PCM WAV
                  ├─ media.detect      → Silences
                  ├─ Transcriber       → Transcript (segments + words)
                  └─ cuts.candidates   → CutCandidates + identity source mapping
```

- `models.py`: Pydantic-контракти, Run/Stage status, входи, виходи, метрики.
- `config.py`: перевірений TOML, неявного dotenv немає.
- `media.py`: детерміновані FFmpeg/FFprobe subprocess без shell, timeout, перевірка WAV.
- `asr.py`: єдина inference-межа, Protocol `Transcriber`; локальний адаптер faster-whisper.
- `cuts.py`: gates часової шкали та консервативні кандидати. Без оцінки змісту.
- `pipeline.py`: порядок етапів, retry, resume/cache, lock, стан і JSONL events.
- `storage.py`: потокові SHA-256, атомарний JSON, локальні файли.

Входи етапу записані як source/artifact hashes; виходи — шлях і SHA-256. Структура
корисного навантаження визначається відповідною Pydantic-моделлю (для WAV — media gate).
Не вводимо універсальний plugin framework: Protocol додається лише там, де вже є
реальна змінна залежність — ASR. Модель/мова/потоки і шляхи інструментів конфігуровані.

## Стан і надійність

Run: pending → running → succeeded/failed; Stage: pending → running → succeeded/failed.
Stage success встановлюється лише після успішної операції, gate і хешування артефакту.
Залишений running після аварії перезапускається. Після retry exhaustion downstream
не виконується. Наступний явний запуск дає новий обмежений набір спроб, а не вічний retry.
Час накопичується для фактично виконаних спроб; cache hit записується окремою подією.
Стан при KeyboardInterrupt позначається failed, незавершений етап лишається running
для відновлення. При SIGKILL останній атомарний snapshot лишається на диску.

Run захищений advisory OS-lock (fcntl/Linux, msvcrt/Windows). Збої не потребують
видалення stale lock. JSON replacement атомарний, але без fsync не гарантується
стійкість до втрати живлення. WAV може лишитися частково записаним, та незавершений
етап не потрапляє в кеш. Корумпований manifest/state не ремонтується автоматично.
Джерело не може лежати всередині власного run, щоб виходи його не перезаписали.

Кеш зв'язаний із source hash/path, повною конфігурацією, версією Harness/FFmpeg/ASR,
для локальної моделі — також із її хешем. Артефакт перевіряється за SHA-256 і gate;
його хеш є ключем залежного етапу. Кеш не спільний між runs, шляхи мають бути стабільні.
Це свідоме спрощення. Модель за upstream short name не має pinned revision: для
повторюваних дослідів потрібні незмінні локальні ваги. Це не distributed lock/store.

## Technical gates V0.1

1. FFprobe: позитивна duration, наявність video/audio, audio start offset ≤ 1 ms.
2. WAV: mono 16 kHz PCM16, тривалість узгоджена з відео.
3. JSON: строгі поля, finite числа, додатні інтервали.
4. Transcript: впорядковані сегменти в source timeline, слова в межах сегмента.
5. Candidates: padded silence intervals без перетину з transcript segments;
   кожен має `requires_review=true`, `approved=false`.

Ці gates не доводять якість розпізнавання, природність стиків чи професійну якість.
Timeline лишається identity: весь source [0, duration] збережений. Source mapping
кандидатів містить source hash, stream, start/end. Справжній output mapping після
перестановки/видалення кліпів з'явиться лише разом із EDL у V0.2.

## Розширення за потребою, без порожніх модулів

| Майбутня можливість | Межа інтеграції та контракт |
|---|---|
| Video/audio preprocessing, VAD | Детерміновані media-етапи та часові інтервали |
| Content Understanding | Окремий inference-адаптер, Transcript → ContentAnalysis |
| Script & Creative Direction | ContentAnalysis/brief → CreativeConcept/semantic beats |
| Design RAG / Explanation KB | Retriever над версіонованими записами; evidence/provenance |
| Media Retrieval | MediaManifest з ліцензією, походженням і локальним шляхом |
| Agent Orchestration | Стан і stage dependencies; ізольовані контексти, явні бюджети |
| Motion Design / Rendering | ScenePlan → composition → preview/render artifacts |
| Independent Evaluation | Фактичне preview + brief → evidence-based Evaluation |
| Technical Validation | Детерміновані validators над timeline/media/composition |
| Evaluator–Optimizer | Маршрутизація дефектів, обмежені revisions, needs_review |
| Experience Memory | Схвалені/відхилені кейси з provenance, а не автоматичне навчання |
| Observability / resources | Існуючі events/elapsed + майбутні RAM/token/cost budgets |

Ці типи — опис меж, не реалізовані Python-класи. Provider-specific об'єкти не повинні
потрапляти в доменні контракти. Deterministic validators та renderer не потребують
LLM-ролей. Творчий evaluator буде незалежним від автора, з окремим контекстом і
фактичними артефактами; жодного self-approval за успішним FFmpeg exit code.

## Компроміси ресурсів

CPU int8 tiny, 2 threads, 1 worker, beam=1; без VAD-залежності та паралельного inference.
Виділення аудіо займає приблизно 32 KB/s диску; runs зберігаються до ручного видалення.
Hash джерела і локальних ваг додає I/O, але захищає від тихого повторного використання.
Масив transcript та сирий FFprobe JSON тримаються в RAM. Жорсткого RAM/ASR timeout
і повного збору CPU/RSS немає; потрібно виміряти Windows/8 GB до production-обіцянок.
