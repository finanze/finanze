import abc

from domain.instrument_exposure import ExposureQuery, PortfolioExposure


class GetPortfolioExposure(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, query: ExposureQuery) -> PortfolioExposure:
        raise NotImplementedError
