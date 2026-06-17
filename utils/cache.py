"""Disk-backed cache for LLM responses — atomic writes, corruption-safe reads."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


class LLMCache:
    """Cache responses by prompt, system prompt, and model.

    Safe under concurrent access: writes are atomic (temp file + rename) and
    reads tolerate corrupt or partially-written files by treating them as a miss.
    """

    def __init__(self, cache_dir: Path | None = None) -> None:
        self.cache_dir = Path(cache_dir or settings.cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _key(prompt: str, system: str, model: str) -> str:
        payload = json.dumps(
            {"prompt": prompt, "system": system, "model": model}, sort_keys=True
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _path(self, prompt: str, system: str, model: str) -> Path:
        return self.cache_dir / f"{self._key(prompt, system, model)}.json"

    def get(self, prompt: str, system: str, model: str) -> str | None:
        """Return a cached response, or None on miss/corruption."""
        path = self._path(prompt, system, model)
        if not path.exists():
            logger.debug("llm_cache_miss", model=model)
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            response = data.get("response")
            if not isinstance(response, str) or not response:
                raise ValueError("invalid cache payload")
            logger.debug("llm_cache_hit", model=model)
            return response
        except (json.JSONDecodeError, ValueError, OSError) as exc:
            # Corrupt or partial file (e.g. interrupted concurrent write):
            # treat as a miss and remove the bad entry.
            logger.warning("llm_cache_corrupt", path=str(path), error=str(exc))
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def set(self, prompt: str, system: str, model: str, response: str) -> None:
        """Persist a response atomically. Empty responses are not cached."""
        if not response:
            logger.debug("llm_cache_skip_empty", model=model)
            return
        path = self._path(prompt, system, model)
        payload = json.dumps({"response": response}, indent=2)
        # Atomic write: write to a temp file in the same directory, then rename.
        # os.replace is atomic on POSIX and Windows, so concurrent readers never
        # observe a partially-written file.
        fd, tmp_name = tempfile.mkstemp(dir=self.cache_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
            os.replace(tmp_name, path)
        except OSError as exc:
            logger.warning("llm_cache_write_failed", error=str(exc))
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
