import logging
from datetime import date, timedelta
from typing import Optional
from urllib.parse import quote

from domain.crypto_price_history import CRYPTO_HISTORY_CURRENCY, CryptoDailyClose
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.external_integration import ExternalIntegrationId
from infrastructure.client.http.backoff import http_get_with_backoff


class CoinGeckoHistoryClient:
    """Daily closes of the last year, which is as far as CoinGecko's public API
    goes back."""

    SOURCE = "coingecko"
    BASE_URL = "https://api.coingecko.com/api/v3"
    TIMEOUT = 8
    MAX_AGE_DAYS = 364

    def __init__(self):
        self._log = logging.getLogger(__name__)

    def covers(self, external_ids: dict[str, str], day: date, today: date) -> bool:
        return (
            bool(external_ids.get(ExternalIntegrationId.COINGECKO.value))
            and (today - day).days < self.MAX_AGE_DAYS
        )

    async def get_close(
        self, external_ids: dict[str, str], day: date
    ) -> Optional[CryptoDailyClose]:
        coin_id = quote(external_ids[ExternalIntegrationId.COINGECKO.value], safe="")
        # the history of a date is its first price, the close of the day before
        following = day + timedelta(days=1)
        try:
            response = await http_get_with_backoff(
                f"{self.BASE_URL}/coins/{coin_id}/history",
                params={
                    "date": following.strftime("%d-%m-%Y"),
                    "localization": "false",
                },
                request_timeout=self.TIMEOUT,
                max_retries=1,
                log=self._log,
            )
            if response.status == 404:
                return None
            if not response.ok:
                raise InstrumentProviderUnavailable(
                    f"CoinGecko history answered {response.status}"
                )
            data = await response.json()
        except InstrumentProviderUnavailable:
            raise
        except Exception as e:
            raise InstrumentProviderUnavailable(str(e)) from e
        market_data = data.get("market_data") if isinstance(data, dict) else None
        prices = (market_data or {}).get("current_price") or {}
        raw = prices.get(CRYPTO_HISTORY_CURRENCY.lower())
        if raw is None:
            return None
        price = Dezimal(str(raw))
        if price <= 0:
            return None
        return CryptoDailyClose(day=day, price=price, source=self.SOURCE)
