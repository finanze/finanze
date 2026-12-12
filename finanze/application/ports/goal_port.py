import abc
from typing import Optional
from uuid import UUID

from domain.goal import Goal


class GoalPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_all(self) -> list[Goal]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, goal_id: UUID) -> Optional[Goal]:
        raise NotImplementedError

    @abc.abstractmethod
    async def save(self, goal: Goal) -> Goal:
        raise NotImplementedError

    @abc.abstractmethod
    async def update(self, goal: Goal):
        raise NotImplementedError

    @abc.abstractmethod
    async def delete(self, goal_id: UUID):
        raise NotImplementedError
