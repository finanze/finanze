from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from unittest.mock import AsyncMock, MagicMock, PropertyMock

from application.use_cases.register_user import RegisterUserImpl
from domain.exception.exceptions import InvalidPassword
from domain.user import User
from domain.user_login import LoginRequest


def _make_user(username: str = "testuser") -> User:
    return User(
        id=uuid4(),
        username=username,
        path=Path(f"/data/{username}"),
        last_login=None,
    )


def _create_mocks(unlocked=False, users=None, existing_user=None):
    source_initiator = MagicMock()
    type(source_initiator).unlocked = PropertyMock(return_value=unlocked)
    source_initiator.initialize = AsyncMock()

    data_manager = MagicMock()
    data_manager.get_users = AsyncMock(return_value=users if users is not None else [])
    data_manager.get_user = AsyncMock(return_value=existing_user)
    data_manager.create_user = AsyncMock(
        side_effect=lambda user_reg: User(
            id=user_reg.id,
            username=user_reg.username,
            path=Path(f"/data/{user_reg.username}"),
            last_login=datetime.now(),
            guest=user_reg.guest,
        )
    )
    data_manager.set_last_user = AsyncMock()
    data_manager.update_user = AsyncMock()

    config_port = MagicMock()
    config_port.connect = AsyncMock()

    sheets_initiator = MagicMock()
    sheets_initiator.connect = MagicMock()

    cloud_register = MagicMock()
    cloud_register.connect = AsyncMock()

    return source_initiator, data_manager, config_port, sheets_initiator, cloud_register


class TestRegisterUserRejection:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("password", [None, "short", "pass word 1234"])
    async def test_raises_on_invalid_password_without_creating_user(self, password):
        source_initiator, data_manager, *ports = _create_mocks()
        use_case = RegisterUserImpl(source_initiator, data_manager, *ports)

        with pytest.raises(InvalidPassword):
            await use_case.execute(LoginRequest(username="alice", password=password))
        data_manager.create_user.assert_not_called()
        source_initiator.initialize.assert_not_called()

    @pytest.mark.asyncio
    async def test_raises_when_source_initiator_is_unlocked(self):
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=True)

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        with pytest.raises(ValueError, match="Cannot register users while logged in"):
            await use_case.execute(LoginRequest(username="alice", password="pass1234"))

    @pytest.mark.asyncio
    async def test_raises_when_user_exists_and_multi_user_not_set(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        existing_user = _make_user("existing")
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[existing_user])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        with pytest.raises(ValueError, match="only one user is supported"):
            await use_case.execute(LoginRequest(username="alice", password="pass1234"))

    @pytest.mark.asyncio
    async def test_raises_when_user_exists_and_multi_user_is_zero(self, monkeypatch):
        monkeypatch.setenv("MULTI_USER", "0")
        existing_user = _make_user("existing")
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[existing_user])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        with pytest.raises(ValueError, match="only one user is supported"):
            await use_case.execute(LoginRequest(username="alice", password="pass1234"))


class TestRegisterUserSuccess:
    @pytest.mark.asyncio
    async def test_registers_user_with_no_existing_users(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", password="secret12"))

        data_manager.create_user.assert_called_once()
        assert data_manager.create_user.call_args[0][0].username == "alice"

        data_manager.set_last_user.assert_called_once()
        assert data_manager.set_last_user.call_args[0][0].username == "alice"

        config_port.connect.assert_called_once()
        assert config_port.connect.call_args[0][0].username == "alice"

        sheets_initiator.connect.assert_called_once()
        assert sheets_initiator.connect.call_args[0][0].username == "alice"

        cloud_register.connect.assert_called_once()
        assert cloud_register.connect.call_args[0][0].username == "alice"

        source_initiator.initialize.assert_called_once()
        params = source_initiator.initialize.call_args[0][0]
        assert params.user.username == "alice"
        assert params.password == "secret12"
        assert params.context.config is config_port

    @pytest.mark.asyncio
    async def test_allows_registration_when_multi_user_enabled(self, monkeypatch):
        monkeypatch.setenv("MULTI_USER", "1")
        existing_user = _make_user("existing")
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[existing_user])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="bob", password="pass1234"))


class TestRegisterUserCallOrder:
    @pytest.mark.asyncio
    async def test_calls_ports_in_correct_order(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[])

        manager = MagicMock()
        manager.attach_mock(data_manager.create_user, "data_manager_create_user")
        manager.attach_mock(data_manager.set_last_user, "data_manager_set_last_user")
        manager.attach_mock(config_port.connect, "config_port_connect")
        manager.attach_mock(sheets_initiator.connect, "sheets_initiator_connect")
        manager.attach_mock(cloud_register.connect, "cloud_register_connect")
        manager.attach_mock(source_initiator.initialize, "source_initiator_initialize")

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", password="secret12"))

        call_names = [c[0] for c in manager.mock_calls]
        assert call_names == [
            "data_manager_create_user",
            "data_manager_set_last_user",
            "config_port_connect",
            "sheets_initiator_connect",
            "cloud_register_connect",
            "source_initiator_initialize",
        ]


class TestGuestRegistration:
    @pytest.mark.asyncio
    async def test_guest_registers_without_password(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", guest=True))

        data_manager.create_user.assert_called_once()
        reg = data_manager.create_user.call_args[0][0]
        assert reg.username == "alice"
        assert reg.guest is True

    @pytest.mark.asyncio
    async def test_guest_skips_source_initialization(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", guest=True))

        source_initiator.initialize.assert_not_called()

    @pytest.mark.asyncio
    async def test_guest_connects_config_sheets_cloud(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(unlocked=False, users=[])

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", guest=True))

        config_port.connect.assert_called_once()
        sheets_initiator.connect.assert_called_once()
        cloud_register.connect.assert_called_once()

    @pytest.mark.asyncio
    async def test_re_register_existing_guest_reuses_user(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        existing_guest = _make_user("alice")
        existing_guest.guest = True
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(
            unlocked=False, users=[existing_guest], existing_user=existing_guest
        )

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", guest=True))

        data_manager.create_user.assert_not_called()
        data_manager.set_last_user.assert_called_once()

    @pytest.mark.asyncio
    async def test_completing_guest_registration_clears_guest_flag(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        existing_guest = _make_user("alice")
        existing_guest.guest = True
        (
            source_initiator,
            data_manager,
            config_port,
            sheets_initiator,
            cloud_register,
        ) = _create_mocks(
            unlocked=False, users=[existing_guest], existing_user=existing_guest
        )

        use_case = RegisterUserImpl(
            source_initiator=source_initiator,
            data_manager=data_manager,
            config_port=config_port,
            sheets_initiator=sheets_initiator,
            cloud_register=cloud_register,
        )

        await use_case.execute(LoginRequest(username="alice", password="secret12"))

        data_manager.update_user.assert_called_once()
        updated_user = data_manager.update_user.call_args[0][0]
        assert updated_user.guest is False
        source_initiator.initialize.assert_called_once()


class TestRegisterUserApiSession:
    def _build(self, mocks):
        api_session_port = MagicMock()
        api_session_port.create.return_value = "issued-token"
        use_case = RegisterUserImpl(*mocks, api_session_port=api_session_port)
        return use_case, api_session_port

    @pytest.mark.asyncio
    async def test_registration_issues_session_token(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        use_case, api_session_port = self._build(_create_mocks(unlocked=False))

        result = await use_case.execute(
            LoginRequest(username="alice", password="secret12")
        )

        assert result.session_token == "issued-token"
        api_session_port.create.assert_called_once_with(remember=False)

    @pytest.mark.asyncio
    async def test_registration_forwards_remember_flag(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        use_case, api_session_port = self._build(_create_mocks(unlocked=False))

        await use_case.execute(
            LoginRequest(username="alice", password="secret12", remember=True)
        )

        api_session_port.create.assert_called_once_with(remember=True)

    @pytest.mark.asyncio
    async def test_guest_registration_issues_no_token(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        use_case, api_session_port = self._build(_create_mocks(unlocked=False))

        result = await use_case.execute(LoginRequest(username="alice", guest=True))

        assert result.session_token is None
        api_session_port.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_failed_initialization_issues_no_token(self, monkeypatch):
        monkeypatch.delenv("MULTI_USER", raising=False)
        mocks = _create_mocks(unlocked=False)
        mocks[0].initialize.side_effect = RuntimeError("init failed")
        use_case, api_session_port = self._build(mocks)

        with pytest.raises(RuntimeError):
            await use_case.execute(LoginRequest(username="alice", password="secret12"))

        api_session_port.create.assert_not_called()
