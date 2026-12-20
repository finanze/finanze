import logging
from typing import Protocol

from domain.crypto import CryptoFetchRequest, CryptoFetchResults
from domain.exception.exceptions import TooManyRequests


class AddressBalanceClient(Protocol):
    async def fetch(self, request: CryptoFetchRequest) -> CryptoFetchResults: ...


async def fetch_with_fallback(
    primary: AddressBalanceClient,
    fallback: AddressBalanceClient,
    request: CryptoFetchRequest,
    log: logging.Logger,
    chain_name: str,
) -> CryptoFetchResults:
    """Asks the primary provider and, if it fails or is rate limited, asks the
    fallback for the addresses the primary did not answer. Whatever the
    primary completed before a rate limit is kept. An error of the fallback
    propagates, so the caller still sees a failure when both are down."""
    results = CryptoFetchResults(results={})
    try:
        return await primary.fetch(request)
    except TooManyRequests as e:
        if isinstance(e.completed, CryptoFetchResults):
            results = e.completed
        log.warning(f"Rate limit hit on the {chain_name} provider, using fallback")
    except Exception as e:
        log.error(f"Error fetching {chain_name} addresses, using fallback: {e}")

    remaining = [addr for addr in request.addresses if addr not in results.results]
    if not remaining:
        return results

    fallback_request = CryptoFetchRequest(
        integrations=request.integrations,
        addresses=remaining,
        txs=request.txs,
        include_wallet_tokens=request.include_wallet_tokens,
    )
    return results + await fallback.fetch(fallback_request)
