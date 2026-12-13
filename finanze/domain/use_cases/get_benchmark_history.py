import abc

from domain.benchmark import BenchmarkHistory, BenchmarkHistoryQuery


class GetBenchmarkHistory(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, query: BenchmarkHistoryQuery) -> BenchmarkHistory:
        raise NotImplementedError
