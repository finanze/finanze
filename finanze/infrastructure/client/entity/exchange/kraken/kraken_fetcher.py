import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from tzlocal import get_localzone

from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from domain.constants import FIAT_CURRENCIES
from domain.crypto import CryptoCurrencyType
from domain.dezimal import Dezimal
from domain.entity_login import EntityLoginParams, EntityLoginResult
from domain.fetch_pointer import FetchPointer
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    GlobalPosition,
    ProductType,
)
from domain.native_entities import KRAKEN
from domain.transactions import AccountTx, CryptoCurrencyTx, Transactions, TxType
from infrastructure.client.entity.exchange.kraken.kraken_client import KrakenClient

EARN_SUFFIXES = {".B", ".F", ".M", ".S"}
SYMBOL_ALIASES = {"XBT": "BTC", "XDG": "DOGE"}
VALUATION_CURRENCIES = ("EUR", "USD")
HISTORY_POINTER = "spot_history"
HISTORY_OVERLAP = timedelta(days=7)


def _symbol(assets: dict, code: str) -> str:
    base, dot, suffix = code.rpartition(".")
    if dot + suffix in EARN_SUFFIXES:
        code = base
    symbol = assets.get(code, {}).get("altname", code)
    return SYMBOL_ALIASES.get(symbol, symbol)


def _trade_date(timestamp: Decimal | int) -> datetime:
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (epoch + timedelta(microseconds=int(timestamp * 1_000_000))).astimezone(
        get_localzone()
    )


class KrakenFetcher(FinancialEntityFetcher):
    def __init__(self):
        self._client = KrakenClient()
        self._log = logging.getLogger(__name__)

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        return await self._client.setup(
            login_params.credentials.get("apiKey", ""),
            login_params.credentials.get("secretKey", ""),
        )

    async def global_position(self) -> GlobalPosition:
        balances = await self._client.get_balances()
        assets = await self._client.get_assets()
        amounts: dict[str, Dezimal] = {}
        for code, balance in balances.items():
            symbol = _symbol(assets, code)
            amounts[symbol] = amounts.get(symbol, Dezimal(0)) + Dezimal(balance)

        accounts = []
        crypto = []
        crypto_symbols = {
            symbol
            for symbol, amount in amounts.items()
            if amount != 0 and symbol not in FIAT_CURRENCIES
        }
        prices = (
            await self._get_prices(assets, crypto_symbols) if crypto_symbols else {}
        )

        for symbol, amount in amounts.items():
            if amount == 0:
                continue
            if symbol in FIAT_CURRENCIES:
                accounts.append(
                    Account(
                        id=uuid4(),
                        total=amount,
                        currency=symbol,
                        type=AccountType.BROKERAGE,
                        name=f"Kraken {symbol}",
                    )
                )
                continue

            asset_price = prices.get(symbol)
            market_value, currency = None, None
            if asset_price:
                price, currency = asset_price
                market_value = amount * price
            crypto.append(
                CryptoCurrencyPosition(
                    id=uuid4(),
                    name=symbol,
                    symbol=symbol,
                    amount=amount,
                    type=CryptoCurrencyType.NATIVE,
                    market_value=market_value,
                    currency=currency,
                )
            )

        return GlobalPosition(
            id=uuid4(),
            entity=KRAKEN,
            products={
                ProductType.ACCOUNT: Accounts(accounts),
                ProductType.CRYPTO: CryptoCurrencies(
                    [CryptoCurrencyWallet(assets=crypto)]
                ),
            },
        )

    async def _get_prices(
        self, assets: dict, symbols: set[str]
    ) -> dict[str, tuple[Dezimal, str]]:
        pairs = await self._client.get_pairs()
        tickers = await self._client.get_tickers()
        quotes = {}
        for code, ticker in tickers.items():
            pair = pairs.get(code)
            if not pair:
                continue
            base = _symbol(assets, pair["base"])
            quote = _symbol(assets, pair["quote"])
            price = Dezimal(ticker["c"][0])
            if price > 0:
                quotes[base, quote] = price

        prices = {}
        for symbol in symbols:
            for currency in VALUATION_CURRENCIES:
                price = quotes.get((symbol, currency))
                inverse = quotes.get((currency, symbol))
                if price is not None:
                    prices[symbol] = price, currency
                    break
                if inverse is not None:
                    prices[symbol] = Dezimal(1) / inverse, currency
                    break
        return prices

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        started = datetime.now(timezone.utc).date()
        context = options.pointer_context
        pointer = context.pointers.get(HISTORY_POINTER) if context else None
        start = None
        if pointer and not options.deep:
            threshold = pointer.threshold - HISTORY_OVERLAP
            start = (threshold - date(1970, 1, 1)).days * 86400

        assets = await self._client.get_assets()
        pairs = await self._client.get_pairs()
        pairs_by_name = dict(pairs)
        for pair in pairs.values():
            for name in (pair.get("altname"), pair.get("wsname")):
                if name:
                    pairs_by_name.setdefault(name, pair)

        account_txs, investment_txs = [], []
        seen = set(registered_txs)
        unknown_pairs = set()
        async for page in self._client.get_trades(start):
            for trade_id, trade in page.items():
                ref = f"trade:{trade_id}"
                if ref in seen:
                    continue
                seen.add(ref)
                pair = pairs_by_name.get(trade["pair"])
                if pair is None:
                    unknown_pairs.add(trade["pair"])
                    continue
                tx = self._map_trade(ref, trade, pair, assets)
                if tx is not None:
                    investment_txs.append(tx)

        if unknown_pairs:
            self._log.warning(
                "Skipped Kraken trades for unrecognized pairs: %s",
                ", ".join(sorted(unknown_pairs)),
            )

        async for page in self._client.get_transfers(start):
            for ledger_id, entry in page.items():
                ref = f"ledger:{ledger_id}"
                if ref in seen:
                    continue
                seen.add(ref)
                tx = self._map_transfer(ref, entry, assets)
                if isinstance(tx, AccountTx):
                    account_txs.append(tx)
                elif tx is not None:
                    investment_txs.append(tx)

        if context:
            context.pointers[HISTORY_POINTER] = FetchPointer(
                entity_id=context.entity_id,
                entity_account_id=context.entity_account_id,
                key=HISTORY_POINTER,
                threshold=started,
            )
        return Transactions(account=account_txs, investment=investment_txs)

    @staticmethod
    def _map_trade(
        ref: str, trade: dict, pair: dict, assets: dict
    ) -> CryptoCurrencyTx | None:
        base = _symbol(assets, pair["base"])
        quote = _symbol(assets, pair["quote"])
        price = Dezimal(trade["price"])
        amount = Dezimal(trade["cost"])
        units = Dezimal(trade["vol"])
        fees = Dezimal(trade["fee"])
        is_buy = trade["type"] == "buy"
        if base in FIAT_CURRENCIES:
            if quote in FIAT_CURRENCIES or price <= 0:
                return None
            base, quote = quote, base
            units, amount = amount, units
            fees /= price
            price = Dezimal(1) / price
            is_buy = not is_buy

        return CryptoCurrencyTx(
            id=uuid4(),
            ref=ref,
            name=f"{base}/{quote}",
            amount=amount,
            currency=quote,
            type=TxType.BUY if is_buy else TxType.SELL,
            date=_trade_date(trade["time"]),
            entity=KRAKEN,
            source=DataSource.REAL,
            product_type=ProductType.CRYPTO,
            currency_amount=units,
            symbol=base,
            price=price,
            fees=fees,
            net_amount=amount + fees if is_buy else amount - fees,
        )

    @staticmethod
    def _map_transfer(
        ref: str, entry: dict, assets: dict
    ) -> AccountTx | CryptoCurrencyTx | None:
        amount = Dezimal(entry["amount"])
        kind = entry["type"]
        if (kind == "deposit" and amount > 0) or (kind == "withdrawal" and amount < 0):
            deposit = kind == "deposit"
        else:
            return None
        amount = abs(amount)
        fees = Dezimal(entry["fee"])
        symbol = _symbol(assets, entry["asset"])
        date = _trade_date(entry["time"])
        net_amount = amount - fees if deposit else amount + fees
        name = f"Kraken {kind}"

        if symbol in FIAT_CURRENCIES:
            return AccountTx(
                id=uuid4(),
                ref=ref,
                name=name,
                amount=amount,
                currency=symbol,
                type=TxType.INFLOW if deposit else TxType.OUTFLOW,
                date=date,
                entity=KRAKEN,
                source=DataSource.REAL,
                product_type=ProductType.ACCOUNT,
                fees=fees,
                retentions=Dezimal(0),
                net_amount=net_amount,
            )

        return CryptoCurrencyTx(
            id=uuid4(),
            ref=ref,
            name=name,
            amount=amount,
            currency=symbol,
            type=TxType.TRANSFER_IN if deposit else TxType.TRANSFER_OUT,
            date=date,
            entity=KRAKEN,
            source=DataSource.REAL,
            product_type=ProductType.CRYPTO,
            currency_amount=net_amount,
            symbol=symbol,
            price=Dezimal(1),
            fees=fees,
            net_amount=net_amount,
        )
