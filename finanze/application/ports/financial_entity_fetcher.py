import abc
from typing import Optional

from domain.auto_contributions import AutoContributions
from domain.entity_login import (
    EntityLoginParams,
    EntityLoginResult,
    LoginResultCode,
    TwoFactor,
)
from domain.exception.exceptions import FeatureNotSupported
from domain.fetch_result import FetchOptions
from domain.global_position import GlobalPosition, HistoricalPosition
from domain.transactions import Transactions


class FinancialEntityFetcher(metaclass=abc.ABCMeta):
    # Asks for FetchOptions.stored_investment_txs when fetching transactions
    uses_stored_investment_txs: bool = False

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        raise NotImplementedError

    def cancel_login(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def global_position(self) -> GlobalPosition:
        raise FeatureNotSupported

    async def auto_contributions(self) -> AutoContributions:
        raise FeatureNotSupported

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        raise FeatureNotSupported

    async def historical_position(self) -> HistoricalPosition:
        raise FeatureNotSupported

    async def request_old_txs_code(self) -> Optional[EntityLoginResult]:
        return None

    async def confirm_old_txs_code(self, two_factor: TwoFactor) -> EntityLoginResult:
        return EntityLoginResult(LoginResultCode.NOT_LOGGED)
