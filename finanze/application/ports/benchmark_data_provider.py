import abc
from typing import Optional

from domain.benchmark import BenchmarkDataset, BenchmarkId


class BenchmarkDataProvider(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_dataset(self, benchmark: BenchmarkId) -> Optional[BenchmarkDataset]:
        """Return the freshest available dataset (remote or locally cached), or
        None when nothing could be loaded."""
        raise NotImplementedError
