import abc
from typing import Optional
from uuid import UUID


class DeleteManualTransaction(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, tx_id: UUID, adjust_position: Optional[bool] = None):
        """Deletes a hand-entered transaction. With ``adjust_position``, a buy
        or sale of a hand-kept stock or fund takes its shares off the holding
        as well."""
        raise NotImplementedError
