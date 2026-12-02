# Робота з AI-Video-Harness

- Читайте AI_VIDEO_HARNESS.md, ARCHITECTURE.md і ROADMAP.md перед зміною контрактів.
- Працюйте в наявному checkout: Cloud-задача вже ізольована. Не створюйте worktree без запиту.
- V0.1 закінчується cut candidates, не semantic editing чи final render.
- Детерміновані операції тримайте окремо від inference. Нові провайдери інтегруйте
  через вузькі контракти; не додавайте agent frameworks без конкретної потреби.
- CPU-first, послідовне важке виконання, Windows 10 / 8 GB RAM — ціль; shell=False,
  pathlib, жодних Unix-only команд у runtime без Windows-гілки.
- Не змінюйте оригінальні медіа. Не комітьте медіа, голос, моделі, runs, ключі чи транскрипти.
- Не надсилайте приватні матеріали API. Платні API не дозволені.
- Не видавайте test doubles за перевірку ASR або технічний gate за творче схвалення.
- Контракти Pydantic версіоновані. При зміні алгоритмів/контрактів оновлюйте версію
  пакета й правила кешу; не повторно використовуйте старі runs під новим кодом.
- Перевірки: `python -m pytest -q`, `ruff check src tests`, `ruff format --check src tests`.
  ASR integration потребує `AVH_TEST_MODEL` та espeak; позначайте skipped окремо.
- У Cloud використовуйте venv `/workspace/venvs/ai-video-harness`; це поза репозиторієм.
- Документація повинна описувати фактичну реалізацію. Важливі обмеження фіксуйте явно.
