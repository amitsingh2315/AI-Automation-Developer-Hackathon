"""Deployment-safe JSON storage for completed prospect research profiles."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_FILE = Path(os.environ.get("RESULTS_FILE", BASE_DIR / "results.json")).resolve()
_storage_lock = Lock()


def _write_results_unlocked(results: list[dict[str, Any]]) -> None:
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_file = RESULTS_FILE.with_suffix(f"{RESULTS_FILE.suffix}.tmp")
    temporary_file.write_text(
        json.dumps(results, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    temporary_file.replace(RESULTS_FILE)


def initialize_results_file() -> None:
    """Create results.json if it is missing and recover safely if it is malformed."""
    with _storage_lock:
        if not RESULTS_FILE.exists():
            _write_results_unlocked([])
            logger.info("Created results storage at %s", RESULTS_FILE)
            return

        try:
            results = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))
            if not isinstance(results, list):
                raise ValueError("Results storage must contain a JSON array.")
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            backup_file = RESULTS_FILE.with_suffix(f"{RESULTS_FILE.suffix}.corrupt-{timestamp}")
            try:
                RESULTS_FILE.replace(backup_file)
            except OSError:
                logger.exception("Could not preserve malformed results storage.")
            _write_results_unlocked([])
            logger.warning("Reset malformed results storage: %s", exc)


def read_results() -> list[dict[str, Any]]:
    initialize_results_file()
    with _storage_lock:
        return json.loads(RESULTS_FILE.read_text(encoding="utf-8"))


def append_result(result: dict[str, Any]) -> None:
    """Append one JSON-serializable result and persist it atomically."""
    initialize_results_file()
    with _storage_lock:
        results = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))
        normalized_result = json.loads(json.dumps(result, ensure_ascii=False, default=str))
        results.append(normalized_result)
        _write_results_unlocked(results)
