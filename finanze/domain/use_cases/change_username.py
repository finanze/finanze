import abc


class ChangeUsername(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, new_username: str):
        raise NotImplementedError
