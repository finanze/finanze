import abc

from domain.goal import Goal


class UpdateGoal(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, goal: Goal):
        raise NotImplementedError
