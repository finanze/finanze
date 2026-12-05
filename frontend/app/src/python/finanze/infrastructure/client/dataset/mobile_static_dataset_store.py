import logging
from typing import Optional

import js

from infrastructure.client.dataset.static_dataset_store import (
    StaticDatasetStore,
    dataset_filename,
)


class MobileStaticDatasetStore(StaticDatasetStore):
    CACHE_DIR = "datasets"

    def __init__(self, namespace: str):
        self._dir = f"{self.CACHE_DIR}/{namespace}"
        self._log = logging.getLogger(__name__)
        self._dir_ready = False

    def _path(self, key: str) -> Optional[str]:
        filename = dataset_filename(key)
        if not filename:
            return None
        return f"{self._dir}/{filename}"

    async def _ensure_dir(self) -> None:
        if self._dir_ready:
            return
        await js.jsBridge.filesystem.createDirectory(self._dir)
        self._dir_ready = True

    async def load(self, key: str) -> Optional[str]:
        path = self._path(key)
        if not path:
            return None
        try:
            exists = await js.jsBridge.filesystem.fileExists(path)
            if not exists:
                return None
            return await js.jsBridge.filesystem.readFile(path, False)
        except Exception as e:
            self._log.warning(f"Failed to read dataset file {path}: {e}")
            return None

    async def save(self, key: str, raw_text: str) -> None:
        path = self._path(key)
        if not path:
            return
        try:
            await self._ensure_dir()
            await js.jsBridge.filesystem.writeFile(path, raw_text, False)
        except Exception as e:
            self._log.warning(f"Failed to persist dataset file {path}: {e}")
