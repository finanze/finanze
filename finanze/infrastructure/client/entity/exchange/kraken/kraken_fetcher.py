import logging
import re
from collections import defaultdict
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

TOKENIZED = "tokenized_asset"
# the same asset staked, in rewards, in a parachain, on hold or tokenized
BALANCE_SUFFIXES = {".B", ".F", ".HOLD", ".M", ".P", ".S", ".T"}
SYMBOL_ALIASES = {"XBT": "BTC", "XDG": "DOGE", "ETH2": "ETH"}
# credits that only pay Kraken's own fees
FEE_CREDITS = "KFEE"
VALUATION_CURRENCIES = ("EUR", "USD")
MOVEMENT_CURRENCY = "EUR"
MOVEMENT_TYPES = "deposit,withdrawal,sale"
HISTORY_POINTER = "spot_history"
HISTORY_OVERLAP = timedelta(days=7)


def _symbol(assets: dict, code: str) -> str:
    base, dot, suffix = code.rpartition(".")
    if dot + suffix in BALANCE_SUFFIXES:
        # bonded staking adds its days, as in DOT28.S
        unbonded = re.sub(r"\d{2}$", "", base)
        code = base if base in assets or unbonded not in assets else unbonded
    symbol = assets.get(code, {}).get("altname", code)
    return SYMBOL_ALIASES.get(symbol, symbol)


def _split_pair(name: str, assets: dict, quotes: set[str]) -> dict | None:
    """Kraken only lists the pairs open today, so the name of a retired one is
    split into its two assets, which are still listed."""
    codes = {asset["altname"]: code for code, asset in assets.items()}
    codes.update((code, code) for code in assets)
    name = name.removesuffix(".d").replace("/", "")
    for end in range(len(name) - 1, 0, -1):
        base, quote = codes.get(name[:end]), codes.get(name[end:])
        if base and quote in quotes:
            return {"base": base, "quote": quote}
    return None


def _trade_date(timestamp: Decimal | int) -> datetime:
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (epoch + timedelta(microseconds=int(timestamp * 1_000_000))).astimezone(
        get_localzone()
    )


def _movement_name(entry: dict) -> str:
    kind, amount = entry["type"], Dezimal(entry["amount"])
    # one that fails is undone by a second entry with the opposite sign
    if (kind == "withdrawal" and amount > 0) or (kind == "deposit" and amount < 0):
        return f"Kraken {kind} returned"
    return f"Kraken {kind}"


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
        tokenized = any(code.endswith(".T") for code in balances)
        if tokenized:
            assets = {**await self._client.get_assets(TOKENIZED), **assets}
        amounts: dict[str, Dezimal] = {}
        for code, balance in balances.items():
            if code == FEE_CREDITS:
                continue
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
            await self._get_prices(assets, crypto_symbols, tokenized)
            if crypto_symbols
            else {}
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
        self, assets: dict, symbols: set[str], tokenized: bool
    ) -> dict[str, tuple[Dezimal, str]]:
        pairs = await self._client.get_pairs()
        tickers = await self._client.get_tickers()
        if tokenized:
            pairs = {**await self._client.get_pairs(TOKENIZED), **pairs}
            tickers = {**await self._client.get_tickers(TOKENIZED), **tickers}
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

        trades = {}
        async for page in self._client.get_trades(start):
            trades.update(page)
        movements = {}
        async for page in self._client.get_ledger(
            start, MOVEMENT_TYPES, valued_in=MOVEMENT_CURRENCY
        ):
            movements.update(page)

        assets = await self._client.get_assets()
        pairs = await self._get_pair_symbols(
            {trade["pair"] for trade in trades.values()}, assets
        )
        txs = [
            self._map_trade(f"trade:{trade_id}", trade, *pairs[trade["pair"]])
            for trade_id, trade in trades.items()
            if trade["pair"] in pairs
        ]
        conversions = defaultdict(list)
        for ledger_id, entry in movements.items():
            if entry["asset"] == FEE_CREDITS:
                continue
            ref = f"ledger:{ledger_id}"
            symbol = _symbol(assets, entry["asset"])
            if entry["type"] not in ("deposit", "withdrawal"):
                conversions[entry["refid"]].append((ref, symbol, entry))
            elif symbol in FIAT_CURRENCIES:
                txs.append(self._map_fiat_transfer(ref, symbol, entry))
            else:
                txs.append(self._map_crypto_movement(ref, symbol, entry))
        for legs in conversions.values():
            txs.extend(self._map_conversion(legs))

        txs = [tx for tx in txs if tx is not None and tx.ref not in registered_txs]
        if context:
            context.pointers[HISTORY_POINTER] = FetchPointer(
                entity_id=context.entity_id,
                entity_account_id=context.entity_account_id,
                key=HISTORY_POINTER,
                threshold=started,
            )
        return Transactions(
            account=[tx for tx in txs if isinstance(tx, AccountTx)],
            investment=[tx for tx in txs if isinstance(tx, CryptoCurrencyTx)],
        )

    async def _get_pair_symbols(
        self, names: set[str], assets: dict
    ) -> dict[str, tuple[str, str]]:
        symbols = {}
        if not names:
            return symbols
        pairs = await self._client.get_pairs()
        quotes = {pair["quote"] for pair in pairs.values()}
        listed = self._pairs_by_name(pairs)
        for name in names:
            pair = listed.get(name) or _split_pair(name, assets, quotes)
            if pair:
                symbols[name] = (
                    _symbol(assets, pair["base"]),
                    _symbol(assets, pair["quote"]),
                )
        if names - symbols.keys():
            listed = self._pairs_by_name(await self._client.get_pairs(TOKENIZED))
            for name in names & listed.keys() - symbols.keys():
                pair = listed[name]
                symbols[name] = pair["base"], _symbol(assets, pair["quote"])
        unknown = names - symbols.keys()
        if unknown:
            self._log.warning(
                "Skipped Kraken trades for unrecognized pairs: %s",
                ", ".join(sorted(unknown)),
            )
        return symbols

    @staticmethod
    def _pairs_by_name(pairs: dict) -> dict[str, dict]:
        names = dict(pairs)
        for pair in pairs.values():
            for name in (pair.get("altname"), pair.get("wsname")):
                if name:
                    names.setdefault(name, pair)
        return names

    @staticmethod
    def _map_trade(
        ref: str, trade: dict, base: str, quote: str
    ) -> CryptoCurrencyTx | None:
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
    def _map_fiat_transfer(ref: str, currency: str, entry: dict) -> AccountTx | None:
        amount = Dezimal(entry["amount"])
        if amount == 0:
            return None
        fees = Dezimal(entry["fee"])
        incoming = amount > 0
        return AccountTx(
            id=uuid4(),
            ref=ref,
            name=_movement_name(entry),
            amount=abs(amount),
            currency=currency,
            type=TxType.INFLOW if incoming else TxType.OUTFLOW,
            date=_trade_date(entry["time"]),
            entity=KRAKEN,
            source=DataSource.REAL,
            product_type=ProductType.ACCOUNT,
            fees=fees,
            retentions=Dezimal(0),
            net_amount=abs(amount - fees),
        )

    def _map_conversion(
        self, legs: list[tuple[str, str, dict]]
    ) -> list[CryptoCurrencyTx | None]:
        """What the Kraken app and its Buy button do: an asset spent and another
        received, which share the reference."""
        crypto = [leg for leg in legs if leg[1] not in FIAT_CURRENCIES]
        cash = [leg for leg in legs if leg[1] in FIAT_CURRENCIES]
        if len(crypto) == 1 and len(cash) == 1:
            _, currency, paid = cash[0]
            return [
                self._map_crypto_movement(
                    *crypto[0],
                    amount=abs(Dezimal(paid["amount"])),
                    currency=currency,
                    fees=Dezimal(paid["fee"]),
                )
            ]
        # between coins there is no price, so each one takes its value that day
        return [self._map_crypto_movement(*leg) for leg in crypto]

    @staticmethod
    def _map_crypto_movement(
        ref: str,
        symbol: str,
        entry: dict,
        amount: Dezimal | None = None,
        currency: str = MOVEMENT_CURRENCY,
        fees: Dezimal = Dezimal(0),
    ) -> CryptoCurrencyTx | None:
        """``amount`` is what was paid or received for the coins, or their value
        at that moment when nothing was."""
        moved = Dezimal(entry["amount"])
        if moved == 0:
            return None
        incoming = moved > 0
        is_trade = entry["type"] not in ("deposit", "withdrawal")
        if amount is None:
            amount = abs(Dezimal(entry.get("quoted_amount") or 0))
        if amount == 0:
            # sold or bought for nothing would count as a loss or a gain
            is_trade = False
        price = amount / abs(moved)
        coin_fee = Dezimal(entry["fee"])
        units = abs(moved - coin_fee)
        amount = price * units
        fees += price * coin_fee
        if is_trade:
            tx_type = TxType.BUY if incoming else TxType.SELL
        else:
            tx_type = TxType.TRANSFER_IN if incoming else TxType.TRANSFER_OUT
        return CryptoCurrencyTx(
            id=uuid4(),
            ref=ref,
            name=f"{symbol}/{currency}" if is_trade else _movement_name(entry),
            amount=amount,
            currency=currency,
            type=tx_type,
            date=_trade_date(entry["time"]),
            entity=KRAKEN,
            source=DataSource.REAL,
            product_type=ProductType.CRYPTO,
            currency_amount=units,
            symbol=symbol,
            price=price,
            fees=fees,
            net_amount=amount + fees if incoming else amount - fees,
        )
