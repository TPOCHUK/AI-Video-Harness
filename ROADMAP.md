# Roadmap

Узгоджено з AI_VIDEO_HARNESS.md. Тут не оголошуються реалізованими наступні версії.

| Версія | Зміст і критерій |
|---|---|
| V0.1 (ця гілка) | Local preprocessing, ASR adapter, timestamped contracts, artifacts, state, retry/resume, conservative cut candidates. FFmpeg pipeline перевірений; реальна модель потребує мережевого доступу/локальних ваг. |
| V0.2 | Content Understanding, перевірений сценарій/EDL, смислова нарізка та source/output mapping зі збереженням думки. |
| V0.3 | Design & Explanation KB, індексація, retrieval, оцінка релевантності. |
| V0.4 | Media Retrieval, provenance та перевірка прав на активи. |
| V0.5 | Creative Director, незалежний Concept Evaluator, Scene Plan. |
| V0.6 | Motion Design, Remotion, фактичні короткі прев'ю. |
| V0.7 | Independent Visual Evaluation, Technical Validation, bounded Optimizer. |
| V0.8 | Контрольовані експерименти, оптимізація контексту/ресурсів, виміряні витрати. |
| V1.0 | Повний workflow на нових відео, прийнятність для монтажера та виміряна економія часу. |

## Перед і під час V0.2

1. Розблокувати модель, виконати реальний ASR smoke test; виміряти український WER
   на дозволеній вручну розміченій вибірці. Окремо перевірити Windows 10 / 8 GB.
2. Побудувати невеликий регресійний набір: тиша, тихе мовлення, повторні дублі,
   довгі паузи, змішані мови, зміщені аудіопотоки. Додати слухову оцінку стиків.
3. Зафіксувати EDL із незмінним source hash, часами джерела/виходу, причинами рішень
   і ручним review gate; перевіряти збереження змісту до будь-якого export.
4. Лише після цього підключати Content Understanding через замінний адаптер, без
   припущення, що Codex-підписка є доступним безкоштовним API.

Повна multi-agent система, retrieval, renderer, voice generation та публікація
не входять до поточної реалізації.
