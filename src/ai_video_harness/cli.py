import argparse
import logging
from pathlib import Path

from .config import Settings
from .pipeline import run


def main() -> int:
    parser = argparse.ArgumentParser(description="Local video preprocessing; no cuts are applied")
    parser.add_argument("source", type=Path)
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--run-id", help="Reuse an ID to resume or validate cached artifacts")
    parser.add_argument("--config", type=Path, help="TOML settings")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        directory = run(args.source, args.runs, Settings.load(args.config), args.run_id)
    except Exception as exc:
        logging.error("Pipeline failed: %s", exc)
        return 1
    logging.info("Artifacts: %s", directory)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
