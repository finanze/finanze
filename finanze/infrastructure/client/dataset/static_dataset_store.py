import re
from abc import ABC, abstractmethod
from typing import Optional

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def dataset_filename(key: str) -> Optional[str]:
    if not _KEY_PATTERN.match(key):
        return None
    return f"{key}.json"


class StaticDatasetStore(ABC):
    @abstractmethod
    async def load(self, key: str) -> Optional[str]:
        pass

    @abstractmethod
    async def save(self, key: str, raw_text: str) -> None:
        pass
