# Roadmap

Джерело задуму — `AI_VIDEO_HARNESS.md`. Нижче — фактичний scope та критерії наступних кроків.

| Версія | Scope | Статус / критерій |
|---|---|---|
| V0.1 | Ingestion, audio, silence, local ASR, transcript, cut candidates, state/cache/gates/logs | Реалізовано; Linux перевірки описані у `VALIDATION.md` |
| V0.2 | Content Understanding, сценарій, EDL та смислова нарізка | Заплановано: збереження думки, перевірені source/output mapping і стики |
| V0.3 | Design & Explanation KB, індексація, retrieval | Заплановано: розмічені запити, виміряна релевантність |
| V0.4 | Media Retrieval, provenance та перевірки активів | Заплановано: релевантні активи з підтвердженими правами |
| V0.5 | Creative Director, Concept Evaluator, Scene Plan | Заплановано: незалежна оцінка задуму перед production |
| V0.6 | Motion Designer, Remotion, короткі preview | Заплановано: фактичні сцени відповідають задуму |
| V0.7 | Independent Evaluator, Technical Validator, Optimizer | Заплановано: evidence-based цільові revisions, budget/needs_review |
| V0.8 | Порівняльні експерименти, ресурси та контекст | Заплановано: виміряні якість, час, витрати й ручні правки |
| V1.0 | Повний pipeline на нових відео | Заплановано: прийняття монтажером і підтверджена економія часу |

Перед розширенням V0.2: перевірити V0.1 на Windows 10 / 8 GB RAM, провести український ASR benchmark із дозволеними даними, виміряти time/RSS на tiny/base. Додати fixtures для stream offsets, audio gaps, frame boundaries та EDL roundtrip. Semantic cut має містити обґрунтування, source/output mapping і перевірку сусідніх мовних стиків; людина погоджує сумнівні рішення. Content model провайдер вибирається після перевірки ліцензії, приватності, ресурсів і доступності, без припущення про безкоштовний API через підписку Codex.

Автоматична публікація, блог, генерація голосу — поза поточним roadmap реалізації. Мультиагентність додається лише за виміряної користі.
