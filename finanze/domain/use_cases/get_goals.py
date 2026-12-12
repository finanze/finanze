import abc

from domain.goal import Goal


class GetGoals(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self) -> list[Goal]:
        raise NotImplementedError
