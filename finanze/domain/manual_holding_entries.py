"""What stocks, funds and coins kept by hand have in common.

Each one names its units, its currency and what it cost in its own way. The
rules about their transactions read and write them through here.
"""

from dataclasses import replace
from typing import Optional, Union

from domain.dezimal import Dezimal
from domain.global_position import (
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    FundDetail,
    ProductType,
    StockDetail,
)
from domain.manual_holdings import crypto_asset_key, holding_asset_key
from domain.money import round_money
from domain.transactions import CryptoCurrencyTx, FundTx, StockTx

HoldingEntry = Union[StockDetail, FundDetail, CryptoCurrencyPosition]
HoldingTx = Union[StockTx, FundTx, CryptoCurrencyTx]
HOLDING_TX_CLASSES = (StockTx, FundTx, CryptoCurrencyTx)


def container_entries(container) -> list[HoldingEntry]:
    """The holdings of a product. Coins are kept inside a wallet."""
    if isinstance(container, CryptoCurrencies):
        return [
            asset for wallet in container.entries or [] for asset in wallet.assets or []
        ]
    return list(getattr(container, "entries", None) or [])


def container_with(container, entries: list[HoldingEntry]):
    """The same product holding ``entries`` instead."""
    if isinstance(container, CryptoCurrencies):
        wallets = container.entries or [CryptoCurrencyWallet()]
        return CryptoCurrencies(entries=[replace(wallets[0], assets=entries)])
    return type(container)(entries=entries)


def entry_asset_key(product_type: ProductType, entry: HoldingEntry) -> str:
    if isinstance(entry, CryptoCurrencyPosition):
        return crypto_asset_key(entry.contract_address, entry.symbol, entry.name)
    return holding_asset_key(
        product_type, entry.isin, getattr(entry, "ticker", None), entry.name
    )


def entry_shares(entry: HoldingEntry) -> Dezimal:
    if isinstance(entry, CryptoCurrencyPosition):
        return entry.amount
    return entry.shares


def entry_currency(entry: HoldingEntry) -> Optional[str]:
    """The currency of what was paid for it, which its trades are in. A coin
    can be worth in one currency and have been paid in another."""
    if isinstance(entry, CryptoCurrencyPosition):
        return entry.investment_currency or entry.currency or None
    return entry.currency


def entry_with(
    entry: HoldingEntry,
    shares: Dezimal,
    cost: Optional[Dezimal],
    market_value: Optional[Dezimal],
) -> HoldingEntry:
    """``entry`` with new figures, in the precision of their currencies. The
    cost and the value stay unknown when they are."""
    currency = entry_currency(entry)
    cost = round_money(cost, currency) if cost is not None else None
    average = cost / shares if cost is not None and shares > 0 else None
    if isinstance(entry, CryptoCurrencyPosition):
        value_currency = entry.currency or currency
        return replace(
            entry,
            amount=shares,
            initial_investment=cost,
            average_buy_price=average,
            investment_currency=(
                currency if cost is not None else entry.investment_currency
            ),
            market_value=(
                round_money(market_value, value_currency)
                if market_value is not None
                else None
            ),
            currency=value_currency if market_value is not None else entry.currency,
        )
    return replace(
        entry,
        shares=shares,
        initial_investment=cost,
        average_buy_price=average,
        market_value=round_money(market_value, currency),
    )


def tx_asset_key(tx: HoldingTx) -> str:
    if isinstance(tx, CryptoCurrencyTx):
        return crypto_asset_key(tx.contract_address, tx.symbol, tx.name)
    return holding_asset_key(
        tx.product_type, tx.isin, getattr(tx, "ticker", None), tx.name
    )


def tx_shares(tx: HoldingTx) -> Optional[Dezimal]:
    if isinstance(tx, CryptoCurrencyTx):
        return tx.currency_amount
    return tx.shares
