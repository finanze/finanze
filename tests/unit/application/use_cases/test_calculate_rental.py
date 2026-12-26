from unittest.mock import AsyncMock, MagicMock

import pytest

from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.rental_calculator_port import RentalCalculatorPort
from application.use_cases.calculate_rental import CalculateRentalImpl
from domain.dezimal import Dezimal
from domain.rental_calculator import RentalFlow, RentalParams


def _params(rent_currency=None) -> RentalParams:
    return RentalParams(
        currency="EUR",
        purchase_price=Dezimal(100),
        market_value=Dezimal(100),
        rents=[RentalFlow(Dezimal(10), currency=rent_currency)],
    )


def _build():
    calculator = MagicMock(spec=RentalCalculatorPort)
    storage = AsyncMock(spec=ExchangeRateStorage)
    return CalculateRentalImpl(calculator, storage), calculator, storage


class TestCalculateRental:
    @pytest.mark.asyncio
    async def test_reads_no_exchange_rates_with_a_single_currency(self):
        uc, calculator, storage = _build()
        params = _params("EUR")

        result = await uc.execute(params)

        assert result is calculator.analyze.return_value
        calculator.analyze.assert_called_once_with(params, {})
        storage.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_passes_the_stored_rates_when_currencies_differ(self):
        uc, calculator, storage = _build()
        storage.get.return_value = {"EUR": {"USD": Dezimal("1.25")}}
        params = _params("USD")

        await uc.execute(params)

        calculator.analyze.assert_called_once_with(params, storage.get.return_value)
