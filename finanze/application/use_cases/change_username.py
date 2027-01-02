import os

from application.ports.data_manager import DataManager
from application.ports.datasource_initiator import DatasourceInitiator
from domain.exception.exceptions import (
    FeatureNotSupported,
    NoUserLogged,
    UserAlreadyExists,
    UserNotFound,
)
from domain.use_cases.change_username import ChangeUsername
from domain.user_login import validate_username


class ChangeUsernameImpl(ChangeUsername):
    def __init__(
        self,
        source_initiator: DatasourceInitiator,
        data_manager: DataManager,
    ):
        self._source_initiator = source_initiator
        self._data_manager = data_manager

    async def execute(self, new_username: str):
        if os.environ.get("ALLOW_USERNAME_CHANGE") != "1":
            raise FeatureNotSupported("Changing the username is not enabled")

        current_user = self._source_initiator.get_user()
        if not self._source_initiator.unlocked or current_user is None:
            raise NoUserLogged()

        validate_username(new_username)

        if new_username == current_user.username:
            return

        if await self._data_manager.get_user(new_username):
            raise UserAlreadyExists(
                f"User with username '{new_username}' already exists."
            )

        # The user in the session keeps the login date from before logging in
        user = await self._data_manager.get_user(current_user.username)
        if user is None:
            raise UserNotFound()

        user.username = new_username
        await self._data_manager.update_user(user)
        self._source_initiator.set_user(user)
