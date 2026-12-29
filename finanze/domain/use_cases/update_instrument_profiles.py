import abc

from domain.instrument_exposure import InstrumentProfilesUpdate


class UpdateInstrumentProfiles(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self) -> InstrumentProfilesUpdate:
        """Registers the stocks, ETFs and funds held now and looks for where and
        in what they invest when it is not known or is old."""
        raise NotImplementedError
