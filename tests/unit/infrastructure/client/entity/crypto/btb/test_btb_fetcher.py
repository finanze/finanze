from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from domain.crypto import CryptoCurrencyType, CryptoFetchRequest, CryptoPositionType
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    ExternalIntegrationRequired,
    IncompleteFetchData,
)
from domain.external_integration import ExternalIntegrationId
from infrastructure.client.crypto.btb.btb_client import BtbClient
from infrastructure.client.entity.crypto.btb.btb_fetcher import BtbFetcher

FAKE_ADDRESS = "0xfa4e000000000000000000000000000000000001"
AWETH = "0xd4a0e0b9149bcee3c920d2e00b5de09138fd8bb7"
WEETH = "0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee"
USDC = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"

LENDING_ACCOUNT = {
    "chainId": 8453,
    "chain": "Base",
    "kind": "lent",
    "name": "Aave V3 account",
    "pool": "0xa238dd80c259a72e81d7e4664a9801593f98d1c5",
    "suppliedUsd": 2677.88,
    "borrowedUsd": 1257.56,
    "healthFactor": 1.79,
    "usd": 1420.32,
}
LENDING_TOKEN = {
    "chainId": 8453,
    "chain": "Base",
    "kind": "aToken",
    "name": "aBasWETH (supplied)",
    "address": AWETH,
    "pool": "0xa238dd80c259a72e81d7e4664a9801593f98d1c5",
    "amount": 1.844497,
    "valueUsd": 2677.09,
    "usd": None,
}
STAKED = {
    "chainId": 1,
    "chain": "Ethereum",
    "kind": "staked",
    "name": "weETH",
    "symbol": "weETH",
    "address": WEETH,
    "amount": "0.004367",
    "usd": 7.09,
}
STABLECOIN = {
    "chainId": 42161,
    "chain": "Arbitrum",
    "kind": "stablecoin",
    "name": "USDC",
    "symbol": "USDC",
    "address": USDC,
    "amount": "158.1633",
    "usd": 158.16,
}
LOCKED = {
    "chainId": 1,
    "chain": "Ethereum",
    "kind": "locked",
    "name": "veYB lock",
    "symbol": "YB",
    "amount": "100",
    "usd": 25,
}
POOL_SHARE = {
    "chainId": 1,
    "chain": "Ethereum",
    "kind": "lp",
    "name": "RISK-WETH",
    "symbol": "RISK-WETH",
    "address": "0x1645f535e5185ba7e0f992c45ea4633b96b9e98f",
    "tokens": [
        {"symbol": "RISK", "amount": "2763182545136.32"},
        {"symbol": "WETH", "amount": "4.3322"},
    ],
    "amount": "2763182545136.32 RISK + 4.3322 WETH",
    "usd": 6287.15,
}
LIQUIDITY = {
    "chain": "Base",
    "dex": "Uniswap V3",
    "pair": "NMB404-WETH",
    "tokenId": "46052",
    "valueUsd": 213.17,
    "uncollectedFeesUsd": 250.42,
    "closed": False,
}


def _portfolio(**protocols):
    return {
        "protocols": [
            {"protocol": name.replace("_", " "), "positions": positions}
            for name, positions in protocols.items()
        ]
    }


def _token(symbol, address, balance, usd, chain_id=1):
    return {
        "chainId": chain_id,
        "address": address,
        "symbol": symbol,
        "name": symbol,
        "decimals": 18,
        "balance": balance,
        "usd": usd,
    }


@pytest.fixture
def client():
    client = AsyncMock(spec=BtbClient)
    client.fetch_portfolio.return_value = _portfolio()
    client.fetch_liquidity_positions.return_value = {"positions": []}
    client.fetch_tokens.return_value = {"tokens": []}
    return client


async def _fetch(client, addresses=(FAKE_ADDRESS,), include_wallet_tokens=False):
    results = await BtbFetcher(client).fetch(
        CryptoFetchRequest(
            integrations={ExternalIntegrationId.BTB_FINANCE: {}},
            addresses=list(addresses),
            include_wallet_tokens=include_wallet_tokens,
        )
    )
    return results.results


async def _assets(client, **kwargs):
    return (await _fetch(client, **kwargs))[FAKE_ADDRESS].assets


def _summary(asset):
    return (
        asset.position_type,
        asset.symbol,
        asset.balance,
        asset.market_value,
        asset.chain,
        asset.protocol,
    )


@pytest.mark.asyncio
async def test_requires_the_integration_to_be_enabled(client):
    with pytest.raises(ExternalIntegrationRequired) as exc_info:
        await BtbFetcher(client).fetch(
            CryptoFetchRequest(integrations={}, addresses=[FAKE_ADDRESS])
        )

    assert exc_info.value.required_integrations == [ExternalIntegrationId.BTB_FINANCE]
    client.fetch_portfolio.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "address", ["bc1qfake", "0x123", "vitalik.eth", f"{FAKE_ADDRESS}\n"]
)
async def test_non_evm_address_is_not_found_and_not_sent(client, address):
    assert await _fetch(client, addresses=[address]) == {address: None}
    client.fetch_portfolio.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_wallet(client):
    assert await _assets(client) == []


@pytest.mark.asyncio
async def test_maps_lending_with_its_debt(client):
    client.fetch_portfolio.return_value = _portfolio(
        Aave_V3=[LENDING_ACCOUNT, LENDING_TOKEN]
    )

    supplied, borrowed = await _assets(client)

    assert _summary(supplied) == (
        CryptoPositionType.SUPPLIED,
        "aBasWETH",
        Dezimal("1.844497"),
        Dezimal("2677.09"),
        "8453",
        "Aave V3",
    )
    assert supplied.contract_address == AWETH
    assert _summary(borrowed) == (
        CryptoPositionType.BORROWED,
        "USD",
        Dezimal("-1257.56"),
        Dezimal("-1257.56"),
        "8453",
        "Aave V3",
    )
    assert borrowed.currency == "USD"


@pytest.mark.asyncio
async def test_two_lending_markets_on_a_chain_keep_their_own_tokens(client):
    other = {"pool": "0x1000000000000000000000000000000000000002"}
    client.fetch_portfolio.return_value = _portfolio(
        Aave_V3=[
            LENDING_ACCOUNT,
            {**LENDING_ACCOUNT, **other, "suppliedUsd": 50, "borrowedUsd": 0},
            LENDING_TOKEN,
            {**LENDING_TOKEN, **other, "address": USDC, "valueUsd": 50},
        ]
    )

    assets = await _assets(client)

    assert [(a.contract_address, a.market_value) for a in assets] == [
        (AWETH, Dezimal("2677.09")),
        (None, Dezimal("-1257.56")),
        (USDC, Dezimal(50)),
    ]


@pytest.mark.asyncio
async def test_lending_total_covers_tokens_without_a_price(client):
    unpriced = {**LENDING_TOKEN, "name": "aBasNEW (supplied)", "valueUsd": None}
    client.fetch_portfolio.return_value = _portfolio(
        Aave_V3=[{**LENDING_ACCOUNT, "borrowedUsd": 0}, LENDING_TOKEN, unpriced]
    )

    assets = await _assets(client)

    # The token without a price has no row of its own, or it could count twice.
    assert [a.symbol for a in assets] == ["aBasWETH", "USD"]
    assert sum((a.market_value for a in assets), Dezimal(0)) == Dezimal("2677.88")


@pytest.mark.asyncio
async def test_maps_position_kinds_and_leaves_wallet_tokens_out(client):
    client.fetch_portfolio.return_value = _portfolio(
        Circle=[STABLECOIN],
        Other=[
            STAKED,
            LOCKED,
            POOL_SHARE,
            {**STAKED, "kind": "vault"},
            {**STAKED, "kind": "deposit"},
            {**STAKED, "kind": "restaked"},
            {**STAKED, "kind": "something new"},
        ],
    )

    assets = await _assets(client)

    assert [a.position_type for a in assets] == [
        CryptoPositionType.STAKED,
        CryptoPositionType.STAKED,
        CryptoPositionType.LP,
        CryptoPositionType.SUPPLIED,
        CryptoPositionType.SUPPLIED,
        CryptoPositionType.STAKED,
        CryptoPositionType.SUPPLIED,
    ]
    pool_share = assets[2]
    assert (pool_share.balance, pool_share.market_value) == (
        Dezimal(1),
        Dezimal("6287.15"),
    )
    client.fetch_tokens.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["stablecoin", "token"])
async def test_coins_held_in_the_wallet_are_not_deposits(client, kind):
    dai = {
        **STABLECOIN,
        "kind": kind,
        "chainId": 1,
        "symbol": "DAI",
        "address": "0x6b175474e89094c44da98b954eedeac495271d0f",
        "amount": "2500",
        "usd": 2500,
    }
    client.fetch_portfolio.return_value = _portfolio(Sky=[dai])
    client.fetch_tokens.return_value = {
        "tokens": [_token("DAI", dai["address"], "2500", 2500)]
    }

    assert await _assets(client) == []

    (holding,) = await _assets(client, include_wallet_tokens=True)
    assert holding.position_type == CryptoPositionType.HOLDING
    assert holding.market_value == Dezimal(2500)


@pytest.mark.asyncio
async def test_rows_without_an_amount_are_skipped(client):
    ens = {
        "chainId": 1,
        "chain": "Ethereum",
        "kind": "deposit",
        "name": "BaseRegistrar (ENSv1 .eth ERC-721)",
        "symbol": "BaseRegistrar (ENSv1 .eth ERC-721)",
        "address": "0x57f1887a8bf19b14fc0df6fd9b2acc9af147ea85",
        "amount": "0",
        "usd": None,
    }
    client.fetch_portfolio.return_value = _portfolio(ENS=[ens], ether=[STAKED])

    assert [a.symbol for a in await _assets(client)] == ["weETH"]


@pytest.mark.asyncio
async def test_maps_the_rewards_of_staked_liquidity(client):
    staked = {"in": "gauge", "reward": "AERO", "earned": 12.5, "earnedUsd": 9.13}
    unearned = {"in": "gauge", "reward": "AERO", "earned": 0.0}
    client.fetch_liquidity_positions.return_value = {
        "positions": [
            {**LIQUIDITY, "uncollectedFeesUsd": 0.0, "staked": staked},
            {**LIQUIDITY, "uncollectedFeesUsd": 0.0, "staked": unearned},
            {**LIQUIDITY, "uncollectedFeesUsd": 0.0, "staked": None},
        ]
    }

    assets = await _assets(client)

    assert [_summary(a) for a in assets if a.symbol == "AERO"] == [
        (
            CryptoPositionType.REWARD,
            "AERO",
            Dezimal("12.5"),
            Dezimal("9.13"),
            "8453",
            "Uniswap V3",
        )
    ]
    assert len(assets) == 4


@pytest.mark.asyncio
async def test_maps_liquidity_and_uncollected_fees(client):
    client.fetch_liquidity_positions.return_value = {"positions": [LIQUIDITY]}

    position, fees = await _assets(client)

    assert _summary(position) == (
        CryptoPositionType.LP,
        "NMB404-WETH",
        Dezimal(1),
        Dezimal("213.17"),
        "8453",
        "Uniswap V3",
    )
    assert fees.position_type == CryptoPositionType.REWARD
    assert fees.market_value == Dezimal("250.42")


@pytest.mark.asyncio
async def test_closed_liquidity_only_counts_its_fees(client):
    closed = {**LIQUIDITY, "closed": True, "valueUsd": 0.0}
    client.fetch_liquidity_positions.return_value = {
        "positions": [closed, {**closed, "uncollectedFeesUsd": 0.0}]
    }

    assert [a.position_type for a in await _assets(client)] == [
        CryptoPositionType.REWARD
    ]


@pytest.mark.asyncio
async def test_unpriced_liquidity_has_no_value(client):
    client.fetch_liquidity_positions.return_value = {
        "positions": [{**LIQUIDITY, "valueUsd": None, "uncollectedFeesUsd": None}]
    }

    (position,) = await _assets(client)

    assert position.market_value is None
    assert position.currency is None


@pytest.mark.asyncio
async def test_wallet_tokens_do_not_repeat_defi_positions(client):
    client.fetch_portfolio.return_value = _portfolio(
        ether=[STAKED], Circle=[STABLECOIN]
    )
    client.fetch_tokens.return_value = {
        "tokens": [
            _token(
                "ETH",
                "0x0000000000000000000000000000000000000000",
                "5.992136703148751223",
                8763.81,
            ),
            _token("weETH", WEETH.upper().replace("0X", "0x"), "0.004367", 7.09),
            _token("weETH", WEETH, "1", 1623.0, chain_id=10),
            _token("USDC", USDC, "158.1633", 158.16, chain_id=42161),
        ]
    }

    assets = await _assets(client, include_wallet_tokens=True)

    assert [(a.symbol, a.chain, a.position_type) for a in assets] == [
        ("weETH", "1", CryptoPositionType.STAKED),
        ("ETH", "1", CryptoPositionType.HOLDING),
        ("weETH", "10", CryptoPositionType.HOLDING),
        ("USDC", "42161", CryptoPositionType.HOLDING),
    ]
    native = assets[1]
    assert native.type == CryptoCurrencyType.NATIVE
    assert native.contract_address is None
    assert native.balance == Dezimal("5.992136703148751223")


@pytest.mark.asyncio
async def test_wallet_tokens_do_not_repeat_deposits_without_a_price(client):
    address = "0x00000000000000000000000000000000000000AA"
    unpriced = {
        **LENDING_TOKEN,
        "name": "aBasNEW (supplied)",
        "address": address,
        "valueUsd": None,
    }
    client.fetch_portfolio.return_value = _portfolio(
        Aave_V3=[{**LENDING_ACCOUNT, "borrowedUsd": 0}, LENDING_TOKEN, unpriced]
    )
    chain_id = LENDING_TOKEN["chainId"]
    client.fetch_tokens.return_value = {
        "tokens": [
            _token("aBasNEW", address.lower(), "5", 100, chain_id=chain_id),
            _token("aBasWETH", LENDING_TOKEN["address"], "1", 1, chain_id=chain_id),
        ]
    }

    assets = await _assets(client, include_wallet_tokens=True)

    assert [a.symbol for a in assets] == ["aBasWETH", "USD"]
    assert sum((a.market_value for a in assets), Dezimal(0)) == Dezimal("2677.88")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method", ["fetch_portfolio", "fetch_liquidity_positions", "fetch_tokens"]
)
async def test_one_incomplete_answer_fails_the_whole_fetch(client, method):
    client.fetch_portfolio.return_value = _portfolio(ether=[STAKED])
    getattr(client, method).side_effect = IncompleteFetchData(["Base"])

    with pytest.raises(IncompleteFetchData) as exc_info:
        await _fetch(client, include_wallet_tokens=True)

    assert exc_info.value.affected == ["Base"]


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["borrowedUsd", "suppliedUsd", "chainId"])
async def test_unreadable_position_is_incomplete_and_not_skipped(client, field):
    account = deepcopy(LENDING_ACCOUNT)
    del account[field]
    client.fetch_portfolio.return_value = _portfolio(
        ether=[STAKED], Aave_V3=[account, LENDING_TOKEN]
    )

    with pytest.raises(IncompleteFetchData):
        await _fetch(client)
