import abc
from uuid import UUID


class DeleteGoal(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, goal_id: UUID):
        raise NotImplementedError
