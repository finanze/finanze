import abc
from typing import Optional

from domain.instrument_exposure import InstrumentProfilesUpdate


class UpdateInstrumentProfiles(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, force: bool = False, key: Optional[str] = None
    ) -> InstrumentProfilesUpdate:
        """Registers the stocks, ETFs and funds held now and looks for where and
        in what they invest when it is not known or is old, or for all of them
        when forced. With a key, only for that one and always."""
        raise NotImplementedError
