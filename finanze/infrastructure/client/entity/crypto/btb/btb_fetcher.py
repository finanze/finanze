import re
from uuid import uuid4

from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from domain.crypto import (
    CryptoCurrencyType,
    CryptoFetchedPosition,
    CryptoFetchRequest,
    CryptoFetchResult,
    CryptoFetchResults,
    CryptoPositionType,
)
from domain.crypto_chain import normalize_crypto_chain
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    ExternalIntegrationRequired,
    IncompleteFetchData,
)
from domain.external_integration import ExternalIntegrationId
from infrastructure.client.crypto.btb.btb_client import BtbClient

CURRENCY = "USD"
EVM_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
NATIVE_ADDRESS = "0x0000000000000000000000000000000000000000"

POSITION_TYPE_MAP = {
    "vault": CryptoPositionType.SUPPLIED,
    "deposit": CryptoPositionType.SUPPLIED,
    "staked": CryptoPositionType.STAKED,
    "restaked": CryptoPositionType.STAKED,
    "locked": CryptoPositionType.STAKED,
    "lp": CryptoPositionType.LP,
}
POOL_SHARE_KIND = "lp"
# Tokens sitting in the wallet, which BTB groups under their issuer.
WALLET_TOKEN_KINDS = {"token", "stablecoin"}
LENDING_ACCOUNT_KIND = "lent"
LENDING_TOKEN_KIND = "aToken"
LENDING_TOKEN_SUFFIX = " (supplied)"

# Liquidity positions carry the chain's display name, not its id.
CHAIN_IDS = {
    "Ethereum": "1",
    "BNB Chain": "56",
    "Unichain": "130",
    "Robinhood Chain": "4663",
    "Arc": "5042",
    "Base": "8453",
    "Elysium": "99901",
}


class BtbFetcher(CryptoEntityFetcher):
    def __init__(self, client: BtbClient):
        self._client = client

    async def fetch(self, request: CryptoFetchRequest) -> CryptoFetchResults:
        if ExternalIntegrationId.BTB_FINANCE not in request.integrations:
            raise ExternalIntegrationRequired([ExternalIntegrationId.BTB_FINANCE])

        results: dict[str, CryptoFetchResult | None] = {}
        for address in request.addresses:
            if not EVM_ADDRESS.fullmatch(address):
                results[address] = None
                continue

            try:
                assets = await self._fetch_assets(
                    address, request.include_wallet_tokens
                )
            except (KeyError, TypeError, AttributeError, ValueError) as e:
                # Skipping what can't be read would look like a withdrawal.
                raise IncompleteFetchData() from e
            results[address] = CryptoFetchResult(address=address, assets=assets)

        return CryptoFetchResults(results=results)

    async def _fetch_assets(
        self, address: str, include_wallet_tokens: bool
    ) -> list[CryptoFetchedPosition]:
        portfolio = await self._client.fetch_portfolio(address)
        liquidity = await self._client.fetch_liquidity_positions(address)

        assets: list[CryptoFetchedPosition] = []
        for protocol in portfolio["protocols"]:
            assets.extend(self._map_protocol(protocol))
        for position in liquidity["positions"]:
            assets.extend(self._map_liquidity(position))

        if include_wallet_tokens:
            tokens = await self._client.fetch_tokens(address)
            counted = {(a.chain, a.contract_address) for a in assets}
            # Those without a price have no row, but are in their account's total.
            counted |= {
                (normalize_crypto_chain(str(p["chainId"])), p["address"].lower())
                for protocol in portfolio["protocols"]
                for p in protocol["positions"]
                if p["kind"] == LENDING_TOKEN_KIND
            }
            assets.extend(
                holding
                for holding in map(self._map_token, tokens["tokens"])
                if holding.contract_address is None
                or (holding.chain, holding.contract_address) not in counted
            )
        return assets

    @classmethod
    def _map_protocol(cls, protocol: dict) -> list[CryptoFetchedPosition]:
        name = protocol["protocol"]
        positions = protocol["positions"]

        assets = []
        for position in positions:
            kind = position["kind"]
            if kind in WALLET_TOKEN_KINDS or kind == LENDING_TOKEN_KIND:
                continue
            if kind == LENDING_ACCOUNT_KIND:
                assets.extend(cls._map_lending_account(name, position, positions))
                continue
            # The amount of a pool share is a text with both of its tokens, so it
            # counts as one position, like the other liquidity positions.
            amount = 1 if kind == POOL_SHARE_KIND else position["amount"]
            assets.append(
                cls._position(
                    symbol=position.get("symbol") or position["name"],
                    name=position["name"],
                    amount=Dezimal(str(amount)),
                    value=position.get("usd"),
                    chain=str(position["chainId"]),
                    protocol=name,
                    position_type=POSITION_TYPE_MAP.get(
                        kind, CryptoPositionType.SUPPLIED
                    ),
                    contract_address=position.get("address"),
                )
            )
        # NFTs such as ENS names, and dust, come with an amount of 0.
        return [asset for asset in assets if asset.balance != 0]

    @classmethod
    def _map_lending_account(
        cls, protocol: str, account: dict, positions: list[dict]
    ) -> list[CryptoFetchedPosition]:
        chain = str(account["chainId"])
        supplied = [
            p
            for p in positions
            if p["kind"] == LENDING_TOKEN_KIND
            and str(p["chainId"]) == chain
            and p["pool"] == account["pool"]
        ]
        priced = [p for p in supplied if p["valueUsd"] is not None]

        assets = [
            cls._position(
                symbol=p["name"].removesuffix(LENDING_TOKEN_SUFFIX),
                name=p["name"].removesuffix(LENDING_TOKEN_SUFFIX),
                amount=Dezimal(str(p["amount"])),
                value=p["valueUsd"],
                chain=chain,
                protocol=protocol,
                position_type=CryptoPositionType.SUPPLIED,
                contract_address=p["address"],
            )
            for p in priced
        ]

        # Tokens without a price are only counted here, as what is left of the
        # account's total. As rows of their own they could be priced again later.
        total = Dezimal(str(account["suppliedUsd"]))
        unpriced = total - sum((a.market_value for a in assets), Dezimal(0))
        if unpriced > 0 and (not priced or len(priced) < len(supplied)):
            assets.append(
                cls._usd_position(
                    account["name"],
                    unpriced,
                    chain,
                    protocol,
                    CryptoPositionType.SUPPLIED,
                )
            )

        borrowed = Dezimal(str(account["borrowedUsd"]))
        if borrowed > 0:
            assets.append(
                cls._usd_position(
                    account["name"],
                    -borrowed,
                    chain,
                    protocol,
                    CryptoPositionType.BORROWED,
                )
            )
        return assets

    @classmethod
    def _map_liquidity(cls, position: dict) -> list[CryptoFetchedPosition]:
        common = {
            "symbol": position["pair"],
            "name": position["pair"],
            "amount": Dezimal(1),
            "chain": CHAIN_IDS.get(position["chain"], position["chain"]),
            "protocol": position["dex"],
        }
        assets = []
        if not position["closed"]:
            assets.append(
                cls._position(
                    **common,
                    value=position["valueUsd"],
                    position_type=CryptoPositionType.LP,
                )
            )
        if position.get("uncollectedFeesUsd"):
            assets.append(
                cls._position(
                    **common,
                    value=position["uncollectedFeesUsd"],
                    position_type=CryptoPositionType.REWARD,
                )
            )
        staked = position.get("staked") or {}
        if staked.get("earnedUsd"):
            assets.append(
                cls._position(
                    symbol=staked["reward"],
                    name=staked["reward"],
                    amount=Dezimal(str(staked["earned"])),
                    value=staked["earnedUsd"],
                    chain=common["chain"],
                    protocol=common["protocol"],
                    position_type=CryptoPositionType.REWARD,
                )
            )
        return assets

    @classmethod
    def _map_token(cls, token: dict) -> CryptoFetchedPosition:
        return cls._position(
            symbol=token["symbol"],
            name=token["name"],
            amount=Dezimal(token["balance"]),
            value=token.get("usd"),
            chain=str(token["chainId"]),
            protocol=None,
            position_type=CryptoPositionType.HOLDING,
            contract_address=token["address"],
        )

    @classmethod
    def _usd_position(
        cls,
        name: str,
        amount: Dezimal,
        chain: str,
        protocol: str,
        position_type: CryptoPositionType,
    ) -> CryptoFetchedPosition:
        return cls._position(
            symbol=CURRENCY,
            name=name,
            amount=amount,
            value=amount,
            chain=chain,
            protocol=protocol,
            position_type=position_type,
        )

    @staticmethod
    def _position(
        *,
        symbol: str,
        name: str,
        amount: Dezimal,
        value,
        chain: str,
        protocol: str | None,
        position_type: CryptoPositionType,
        contract_address: str | None = None,
    ) -> CryptoFetchedPosition:
        is_native = contract_address == NATIVE_ADDRESS
        return CryptoFetchedPosition(
            id=uuid4(),
            symbol=symbol,
            balance=amount,
            type=CryptoCurrencyType.NATIVE if is_native else CryptoCurrencyType.TOKEN,
            name=name,
            contract_address=None
            if is_native or not contract_address
            else contract_address.lower(),
            chain=normalize_crypto_chain(chain),
            protocol=protocol,
            position_type=position_type,
            market_value=Dezimal(str(value)) if value is not None else None,
            currency=CURRENCY if value is not None else None,
        )
