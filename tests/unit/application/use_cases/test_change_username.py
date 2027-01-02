from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from application.ports.data_manager import DataManager
from application.ports.datasource_initiator import DatasourceInitiator
from application.use_cases.change_username import ChangeUsernameImpl
from domain.exception.exceptions import (
    FeatureNotSupported,
    InvalidUsername,
    NoUserLogged,
    UserAlreadyExists,
    UserNotFound,
)
from domain.user import User

PREVIOUS_LOGIN = datetime(2026, 1, 1)
CURRENT_LOGIN = datetime(2026, 1, 2)


def _make_user(username: str = "alice", last_login: datetime = CURRENT_LOGIN) -> User:
    return User(
        id=uuid4(),
        username=username,
        path=Path("/data/user"),
        last_login=last_login,
    )


def _build(stored: list[User], session_user: User | None, unlocked: bool = True):
    source_initiator = MagicMock(spec=DatasourceInitiator)
    source_initiator.unlocked = unlocked
    source_initiator.get_user.return_value = session_user

    data_manager = AsyncMock(spec=DataManager)
    data_manager.get_user.side_effect = lambda username: next(
        (user for user in stored if user.username == username), None
    )
    use_case = ChangeUsernameImpl(source_initiator, data_manager)
    return use_case, source_initiator, data_manager


@pytest.fixture(autouse=True)
def allowed(monkeypatch):
    monkeypatch.setenv("ALLOW_USERNAME_CHANGE", "1")


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "0", "true"])
async def test_is_rejected_unless_the_variable_is_one(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("ALLOW_USERNAME_CHANGE")
    else:
        monkeypatch.setenv("ALLOW_USERNAME_CHANGE", value)
    user = _make_user()
    use_case, source_initiator, data_manager = _build([user], user)

    with pytest.raises(FeatureNotSupported):
        await use_case.execute("bob")

    data_manager.update_user.assert_not_awaited()
    source_initiator.set_user.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("has_user", [True, False])
async def test_needs_an_open_session(has_user):
    user = _make_user()
    use_case, _, data_manager = _build(
        [user], user if has_user else None, unlocked=not has_user
    )

    with pytest.raises(NoUserLogged):
        await use_case.execute("bob")

    data_manager.update_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejects_invalid_names():
    user = _make_user()
    use_case, _, data_manager = _build([user], user)

    with pytest.raises(InvalidUsername):
        await use_case.execute("not valid")

    data_manager.update_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejects_the_name_of_another_user():
    user = _make_user()
    use_case, source_initiator, data_manager = _build([user, _make_user("bob")], user)

    with pytest.raises(UserAlreadyExists):
        await use_case.execute("bob")

    data_manager.update_user.assert_not_awaited()
    source_initiator.set_user.assert_not_called()


@pytest.mark.asyncio
async def test_keeping_the_same_name_changes_nothing():
    user = _make_user()
    use_case, _, data_manager = _build([user], user)

    await use_case.execute("alice")

    data_manager.update_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_fails_when_the_stored_user_is_missing():
    use_case, source_initiator, data_manager = _build([], _make_user())

    with pytest.raises(UserNotFound):
        await use_case.execute("bob")

    data_manager.update_user.assert_not_awaited()
    source_initiator.set_user.assert_not_called()


@pytest.mark.asyncio
async def test_renames_the_stored_user_and_the_one_in_the_session():
    stored = _make_user()
    session_user = User(
        id=stored.id,
        username=stored.username,
        path=stored.path,
        last_login=PREVIOUS_LOGIN,
    )
    use_case, source_initiator, data_manager = _build([stored], session_user)

    await use_case.execute("bob")

    renamed = data_manager.update_user.await_args.args[0]
    assert renamed.id == session_user.id
    assert renamed.username == "bob"
    assert renamed.last_login == CURRENT_LOGIN
    source_initiator.set_user.assert_called_once_with(renamed)
