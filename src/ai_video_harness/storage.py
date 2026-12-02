import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from .models import Contract


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def save(path: Path, value: Contract) -> None:
    """Atomic replacement on the same filesystem, including Windows."""
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(value.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read(path: Path, model):
    return model.model_validate(json.loads(path.read_text(encoding="utf-8")))
