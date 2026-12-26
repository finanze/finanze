from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.rental_calculator_port import RentalCalculatorPort
from domain.rental_calculator import RentalAnalysis, RentalParams
from domain.use_cases.calculate_rental import CalculateRental


class CalculateRentalImpl(CalculateRental):
    def __init__(
        self,
        rental_calculator: RentalCalculatorPort,
        exchange_rate_storage: ExchangeRateStorage,
    ):
        self._rental_calculator = rental_calculator
        self._exchange_rate_storage = exchange_rate_storage

    async def execute(self, params: RentalParams) -> RentalAnalysis:
        rates = (
            await self._exchange_rate_storage.get()
            if params.has_foreign_currency
            else {}
        )
        return self._rental_calculator.analyze(params, rates)
