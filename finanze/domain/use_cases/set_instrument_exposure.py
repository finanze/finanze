import abc

from domain.instrument_exposure import ManualExposureRequest


class SetInstrumentExposure(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ManualExposureRequest):
        raise NotImplementedError
