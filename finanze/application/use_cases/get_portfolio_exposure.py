from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.instrument_port import InstrumentPort
from application.ports.position_port import PositionPort
from domain.exchange_rate import CurrencyConverter
from domain.global_position import PositionQueryRequest
from domain.instrument_exposure import (
    EXPOSURE_PRODUCTS,
    ZERO,
    ExposureDimension,
    ExposureHolding,
    ExposureQuery,
    PortfolioExposure,
    distribute,
    held_instruments,
)
from domain.use_cases.get_portfolio_exposure import GetPortfolioExposure


class GetPortfolioExposureImpl(GetPortfolioExposure):
    def __init__(
        self,
        instrument_port: InstrumentPort,
        position_port: PositionPort,
        entity_port: EntityPort,
        exchange_rate_storage: ExchangeRateStorage,
    ):
        self._instrument_port = instrument_port
        self._position_port = position_port
        self._entity_port = entity_port
        self._exchange_rate_storage = exchange_rate_storage

    async def execute(self, query: ExposureQuery) -> PortfolioExposure:
        disabled = await self._entity_port.get_disabled_entities()
        positions = await self._position_port.get_last_grouped_by_entity(
            PositionQueryRequest(
                entities=query.entities,
                excluded_entities=[entity.id for entity in disabled],
                products=[
                    product
                    for product in EXPOSURE_PRODUCTS
                    if not query.products or product in query.products
                ],
            )
        )
        known = {
            instrument.key: instrument
            for instrument in await self._instrument_port.get_all()
        }
        converter = CurrencyConverter(await self._exchange_rate_storage.get())

        holdings = []
        for held in held_instruments(positions.values()):
            instrument = known.get(held.key)
            holdings.append(
                ExposureHolding(
                    key=held.key,
                    code=held.code,
                    kind=held.kind,
                    name=held.name,
                    ticker=held.ticker,
                    issuer=held.issuer,
                    has_sheet=held.sheet_url is not None,
                    value=round(
                        sum(
                            (
                                # without a rate it cannot be added up
                                converter.convert(value, currency, query.currency)
                                or ZERO
                                for value, currency in held.values
                            ),
                            ZERO,
                        ),
                        2,
                    ),
                    region=instrument and instrument.exposure(ExposureDimension.REGION),
                    sector=instrument and instrument.exposure(ExposureDimension.SECTOR),
                )
            )
        holdings.sort(key=lambda holding: (-holding.value, holding.name))
        return PortfolioExposure(
            currency=query.currency,
            total=sum((holding.value for holding in holdings), ZERO),
            regions=distribute(holdings, ExposureDimension.REGION),
            sectors=distribute(holdings, ExposureDimension.SECTOR),
            holdings=holdings,
        )
