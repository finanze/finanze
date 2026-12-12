import abc

from domain.goal import Goal


class CreateGoal(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, goal: Goal) -> Goal:
        raise NotImplementedError
