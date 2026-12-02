import argparse
import logging
from pathlib import Path

from .config import Settings
from .pipeline import run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Video Harness V0.1 — local preprocessing")
    parser.add_argument("video", type=Path)
    parser.add_argument(
        "--config", type=Path, help="Settings JSON; env overrides storage/tool paths"
    )
    parser.add_argument("--run-id", help="Reuse an ID to resume with identical source/config")
    parser.add_argument("--model", help="faster-whisper model name or local CTranslate2 directory")
    parser.add_argument("--language", help="ISO language code, e.g. uk; default auto-detect")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = Settings.load(args.config)
        updates = {
            k: v
            for k, v in {"model": args.model, "language": args.language}.items()
            if v is not None
        }
        config = Settings.model_validate({**config.model_dump(), **updates})
        state = run_pipeline(args.video, config, args.run_id)
    except (Exception, KeyboardInterrupt) as exc:
        logging.error("Pipeline failed: %s", exc)
        return 1
    print(f"{state.run_id}: {state.status}; {config.runs_dir / state.run_id / 'state.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
