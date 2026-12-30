import abc

from domain.instrument_exposure import ExposureLookup, RegisteredInstrument


class InstrumentExposureProvider(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def lookup(self, instrument: RegisteredInstrument) -> ExposureLookup:
        """What is known of the instrument, the most reliable source first. It
        stops asking as soon as nothing else is needed, and never raises."""
        raise NotImplementedError
