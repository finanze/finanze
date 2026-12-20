import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Optional

from application.ports.crypto_price_history_provider import (
    CryptoPriceHistoryProvider,
)
from domain.crypto_price_history import CryptoDailyClose, agree
from domain.exception.exceptions import InstrumentProviderUnavailable
from infrastructure.client.rates.crypto.coingecko_history_client import (
    CoinGeckoHistoryClient,
)
from infrastructure.client.rates.crypto.defillama_client import DefiLlamaClient


class CryptoPriceHistoryAdapter(CryptoPriceHistoryProvider):
    """Asks every provider that covers the day at once. The first one to know it
    gives the price, as long as the others that do know it agree."""

    def __init__(self, clients: Optional[list] = None):
        self._clients = (
            clients
            if clients is not None
            else [CoinGeckoHistoryClient(), DefiLlamaClient()]
        )
        self._log = logging.getLogger(__name__)

    async def get_close(
        self, external_ids: dict[str, str], day: date
    ) -> Optional[CryptoDailyClose]:
        today = datetime.now(timezone.utc).date()
        clients = [
            client
            for client in self._clients
            if client.covers(external_ids, day, today)
        ]
        answers = await asyncio.gather(
            *(client.get_close(external_ids, day) for client in clients),
            return_exceptions=True,
        )
        closes: list[CryptoDailyClose] = []
        failed = False
        for answer in answers:
            if isinstance(answer, InstrumentProviderUnavailable):
                failed = True
                self._log.warning("A crypto price provider failed: %s", answer)
            elif isinstance(answer, BaseException):
                raise answer
            elif answer is not None:
                closes.append(answer)
        if not closes:
            if failed:
                raise InstrumentProviderUnavailable("No crypto price provider answered")
            return None
        first = closes[0]
        for other in closes[1:]:
            if not agree(first.price, other.price):
                self._log.warning(
                    "%s and %s do not agree on the close of %s",
                    first.source,
                    other.source,
                    day,
                )
                return None
        return first
