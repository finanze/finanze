import sqlite3
from dataclasses import replace
from datetime import date, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal
from pydantic import ValidationError

from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.global_position import ProductType, UnreadProduct
from domain.transactions import (
    AccountTx,
    AccountTxSelection,
    DepositTx,
    FundTx,
    RealEstateCFTx,
    StockTx,
    TransactionQueryRequest,
    Transactions,
    TxType,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.transaction.transaction_repository import (
    TransactionSQLRepository,
)


@pytest_asyncio.fixture
async def setup():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE sys_config (key TEXT PRIMARY KEY, value TEXT)")
    connection.execute(
        "CREATE TABLE entity_accounts (id CHAR(36) PRIMARY KEY, deleted_at TIMESTAMP)"
    )
    connection.execute(
        """
        CREATE TABLE entities (
            id CHAR(36) PRIMARY KEY,
            name TEXT,
            natural_id TEXT,
            type TEXT,
            origin TEXT,
            icon_url TEXT
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE investment_transactions (
            id CHAR(36) PRIMARY KEY,
            ref TEXT NOT NULL,
            name TEXT NOT NULL,
            amount TEXT NOT NULL,
            currency CHAR(3) NOT NULL,
            type VARCHAR(32) NOT NULL,
            date DATETIME NOT NULL,
            entity_id CHAR(36) NOT NULL,
            is_real BOOLEAN NOT NULL,
            source TEXT NOT NULL,
            product_type VARCHAR(32),
            created_at DATETIME NOT NULL,
            isin TEXT,
            ticker TEXT,
            market TEXT,
            shares TEXT,
            price TEXT,
            net_amount TEXT,
            fees TEXT,
            retentions TEXT,
            order_date DATETIME,
            linked_tx TEXT,
            interests TEXT,
            iban TEXT,
            portfolio_name TEXT,
            product_subtype TEXT,
            asset_contract_address TEXT,
            entity_account_id CHAR(36),
            split_ratio TEXT,
            retentions_estimated BOOLEAN NOT NULL DEFAULT FALSE
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE account_transactions (
            id CHAR(36) PRIMARY KEY,
            ref TEXT NOT NULL,
            name TEXT NOT NULL,
            amount TEXT NOT NULL,
            currency CHAR(3) NOT NULL,
            type VARCHAR(32) NOT NULL,
            date DATETIME NOT NULL,
            entity_id CHAR(36) NOT NULL,
            is_real BOOLEAN NOT NULL,
            source TEXT NOT NULL,
            created_at DATETIME NOT NULL,
            fees TEXT,
            retentions TEXT,
            interest_rate TEXT,
            avg_balance TEXT,
            net_amount TEXT,
            entity_account_id CHAR(36),
            counterparty TEXT,
            iban TEXT,
            linked_tx TEXT,
            labels_locked BOOLEAN NOT NULL DEFAULT FALSE,
            retentions_estimated BOOLEAN NOT NULL DEFAULT FALSE
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE account_transaction_labels (
            tx_id CHAR(36) NOT NULL,
            label_id CHAR(36) NOT NULL,
            origin VARCHAR(16) NOT NULL,
            rule_id CHAR(36),
            provider TEXT,
            confidence TEXT,
            created_at DATETIME NOT NULL,
            PRIMARY KEY (tx_id, label_id)
        )
        """
    )
    connection.execute(
        "CREATE TABLE account_transfer_pairs "
        "(tx_id CHAR(36) PRIMARY KEY, paired_tx_id CHAR(36), rule_id CHAR(36))"
    )
    connection.commit()
    yield TransactionSQLRepository(DBClient(connection)), connection
    connection.close()


@pytest.mark.asyncio
async def test_stock_split_ratio_and_null_shares_roundtrip(setup):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Broker",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, natural_id, type, origin, icon_url) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            str(entity.id),
            entity.name,
            entity.natural_id,
            entity.type.value,
            entity.origin.value,
            entity.icon_url,
        ),
    )
    connection.commit()
    transaction = StockTx(
        id=uuid4(),
        ref="split-1",
        name="ACME 2-for-1 split",
        amount=Dezimal(0),
        currency="USD",
        type=TxType.SPLIT,
        date=datetime(2025, 6, 1, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.MANUAL,
        product_type=ProductType.STOCK_ETF,
        isin="US0000000001",
        ticker="ACME",
        shares=None,
        price=Dezimal(0),
        fees=Dezimal(0),
        retentions=Dezimal(0),
        split_ratio=Dezimal("2"),
    )

    await repository.save(Transactions(investment=[transaction]))
    loaded = await repository.get_by_id(transaction.id)

    assert isinstance(loaded, StockTx)
    assert loaded.type == TxType.SPLIT
    assert loaded.shares is None
    assert loaded.split_ratio == Dezimal("2")

    filtered = await repository.get_by_filters(TransactionQueryRequest())

    assert len(filtered) == 1
    assert isinstance(filtered[0], StockTx)
    assert filtered[0].split_ratio == Dezimal("2")


@pytest_asyncio.fixture
async def sortable_transactions(setup):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Bank and broker",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    connection.commit()
    account_txs = []
    investment_txs = []
    for index, amount in enumerate(["10", "-2.25", "100.25", "0", "2.5", "-10.5"]):
        common = {
            "id": uuid4(),
            "ref": f"tx-{index}",
            "name": f"Transaction {index}",
            "amount": Dezimal(amount),
            "currency": "EUR",
            "date": datetime(2026, 1, index + 1, tzinfo=tzlocal()),
            "entity": entity,
            "source": DataSource.MANUAL,
            "fees": Dezimal(0),
            "retentions": Dezimal(0),
        }
        if index % 2:
            account_txs.append(
                AccountTx(
                    **common, type=TxType.OUTFLOW, product_type=ProductType.ACCOUNT
                )
            )
        else:
            investment_txs.append(
                StockTx(
                    **common,
                    type=TxType.BUY,
                    product_type=ProductType.STOCK_ETF,
                    shares=Dezimal(1),
                    price=Dezimal(amount),
                )
            )
    await repository.save(Transactions(investment=investment_txs, account=account_txs))
    return repository


@pytest_asyncio.fixture
async def searchable_transactions(setup):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Bank and broker",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    connection.commit()
    common = {
        "amount": Dezimal("100"),
        "currency": "EUR",
        "date": datetime(2026, 1, 1, tzinfo=tzlocal()),
        "entity": entity,
        "source": DataSource.MANUAL,
        "fees": Dezimal(0),
        "retentions": Dezimal(0),
    }
    stock = StockTx(
        **common,
        id=uuid4(),
        ref="stock",
        name="Technology stock",
        type=TxType.BUY,
        product_type=ProductType.STOCK_ETF,
        isin="US0378331005",
        price=Dezimal("100"),
    )
    fund = FundTx(
        **common,
        id=uuid4(),
        ref="fund",
        name="Global fund",
        type=TxType.BUY,
        product_type=ProductType.FUND,
        isin="IE00B4L5Y983",
        price=Dezimal("100"),
        net_amount=Dezimal("100"),
    )
    account = AccountTx(
        **common,
        id=uuid4(),
        ref="account",
        name="Card payment",
        type=TxType.OUTFLOW,
        product_type=ProductType.ACCOUNT,
        counterparty="Merchant Ltd",
    )
    await repository.save(Transactions(investment=[stock, fund], account=[account]))
    return repository, connection


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("search", "product_types", "expected_refs"),
    [
        ("us0378331005", None, ["stock"]),
        ("  us0378331005  ", [], ["stock"]),
        ("378331", [ProductType.STOCK_ETF], ["stock"]),
        ("us0378", [ProductType.ACCOUNT, ProductType.STOCK_ETF], ["stock"]),
        ("ie00b4l5y983", None, ["fund"]),
        ("b4l5y", [ProductType.FUND], ["fund"]),
        ("b4l5y", [ProductType.STOCK_ETF, ProductType.FUND], ["fund"]),
        ("us0378", [ProductType.ACCOUNT], []),
        ("ie00b4l5y983", [ProductType.STOCK_ETF], []),
        ("global", [ProductType.FUND], ["fund"]),
        ("merchant", [ProductType.ACCOUNT], ["account"]),
    ],
)
async def test_get_by_filters_searches_investment_isins(
    searchable_transactions, search, product_types, expected_refs
):
    repository, _ = searchable_transactions
    transactions = await repository.get_by_filters(
        TransactionQueryRequest(search=search, product_types=product_types)
    )

    assert [transaction.ref for transaction in transactions] == expected_refs


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("product_types", "unlabeled", "searches_isin"),
    [
        (None, False, True),
        ([], False, True),
        ([ProductType.STOCK_ETF], False, True),
        ([ProductType.FUND], False, True),
        ([ProductType.ACCOUNT, ProductType.FUND], False, True),
        ([ProductType.ACCOUNT], False, False),
        ([ProductType.DEPOSIT], False, False),
        ([ProductType.ACCOUNT, ProductType.CRYPTO], False, False),
        (None, True, False),
        ([ProductType.FUND], True, False),
    ],
)
async def test_get_by_filters_only_searches_isin_when_eligible(
    searchable_transactions, product_types, unlabeled, searches_isin
):
    repository, connection = searchable_transactions
    statements = []
    connection.set_trace_callback(statements.append)
    try:
        await repository.get_by_filters(
            TransactionQueryRequest(
                search="unmatched", product_types=product_types, unlabeled=unlabeled
            )
        )
    finally:
        connection.set_trace_callback(None)

    search_statement = next(
        statement for statement in statements if "tx.counterparty GLOB" in statement
    )
    assert ("tx.isin LIKE" in search_statement) is searches_isin


@pytest_asyncio.fixture
async def accented_transaction(searchable_transactions):
    repository, _ = searchable_transactions
    account = (
        await repository.get_by_filters(TransactionQueryRequest(search="merchant"))
    )[0]
    accented = replace(
        account,
        id=uuid4(),
        ref="accented",
        name="Bizum enviado a SENÉN FERN",
        counterparty="Peña [50%]*?",
    )
    await repository.save(Transactions(account=[accented]))
    return repository


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("search", "expected_refs"),
    [
        ("sen", ["accented"]),
        ("sene", ["accented"]),
        ("SENE", ["accented"]),
        ("sené", ["accented"]),
        ("SENÉ", ["accented"]),
        ("senÉn fern", ["accented"]),
        ("pena", ["accented"]),
        ("PEÑA", ["accented"]),
        ("[50%]*?", ["accented"]),
        ("sen*", []),
        ("sen?n", []),
        ("senan", []),
    ],
)
async def test_search_ignores_accents_and_case(
    accented_transaction, search, expected_refs
):
    transactions = await accented_transaction.get_by_filters(
        TransactionQueryRequest(search=search)
    )
    selected = await accented_transaction.get_account_txs(
        AccountTxSelection(search=search)
    )

    assert [transaction.ref for transaction in transactions] == expected_refs
    assert [transaction.ref for transaction in selected] == expected_refs


@pytest.mark.asyncio
async def test_isin_search_respects_other_filters_and_pagination(
    searchable_transactions,
):
    repository, connection = searchable_transactions
    stock = (
        await repository.get_by_filters(TransactionQueryRequest(search="technology"))
    )[0]
    other_entity = replace(stock.entity, id=uuid4(), name="Other broker")
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (
            str(other_entity.id),
            other_entity.name,
            other_entity.type.value,
            other_entity.origin.value,
        ),
    )
    connection.commit()
    other_stock = replace(
        stock,
        id=uuid4(),
        ref="other-stock",
        name=f"Sale {stock.isin}",
        type=TxType.SELL,
        date=datetime(2026, 1, 2, tzinfo=tzlocal()),
        entity=other_entity,
        source=DataSource.REAL,
    )
    await repository.save(Transactions(investment=[other_stock]))

    async def refs(**filters):
        transactions = await repository.get_by_filters(
            TransactionQueryRequest(search=stock.isin, **filters)
        )
        return [transaction.ref for transaction in transactions]

    assert await refs() == ["other-stock", "stock"]
    assert await refs(page=1, limit=1) == ["other-stock"]
    assert await refs(page=2, limit=1) == ["stock"]
    assert await refs(page=3, limit=1) == []
    assert await refs(entities=[other_entity.id]) == ["other-stock"]
    assert await refs(excluded_entities=[other_entity.id]) == ["stock"]
    assert await refs(types=[TxType.SELL]) == ["other-stock"]
    assert await refs(from_date=other_stock.date) == ["other-stock"]


@pytest.mark.asyncio
async def test_isin_search_escapes_wildcards_and_handles_missing_isin(
    searchable_transactions,
):
    repository, _ = searchable_transactions
    stock = (
        await repository.get_by_filters(TransactionQueryRequest(search="technology"))
    )[0]
    literal = replace(stock, id=uuid4(), ref="literal", isin="US%_\\TEST")
    decoy = replace(stock, id=uuid4(), ref="decoy", isin="USABXTEST")
    missing = replace(
        stock, id=uuid4(), ref="missing", name="Missing ISIN asset", isin=None
    )
    await repository.save(Transactions(investment=[literal, decoy, missing]))

    literal_matches = await repository.get_by_filters(
        TransactionQueryRequest(search="%_\\")
    )
    name_matches = await repository.get_by_filters(
        TransactionQueryRequest(search="missing isin")
    )

    assert [transaction.ref for transaction in literal_matches] == ["literal"]
    assert [transaction.ref for transaction in name_matches] == ["missing"]


@pytest.mark.asyncio
async def test_isin_search_does_not_match_other_investment_products(
    searchable_transactions,
):
    repository, connection = searchable_transactions
    stock = (
        await repository.get_by_filters(TransactionQueryRequest(search="technology"))
    )[0]
    deposit = DepositTx(
        id=uuid4(),
        ref="deposit",
        name="Deposit",
        amount=stock.amount,
        currency=stock.currency,
        type=TxType.INTEREST,
        date=stock.date,
        entity=stock.entity,
        source=stock.source,
        product_type=ProductType.DEPOSIT,
        fees=Dezimal(0),
        retentions=Dezimal(0),
        net_amount=stock.amount,
    )
    await repository.save(Transactions(investment=[deposit]))
    connection.execute(
        "UPDATE investment_transactions SET isin = ? WHERE id = ?",
        (stock.isin, str(deposit.id)),
    )
    connection.commit()

    transactions = await repository.get_by_filters(
        TransactionQueryRequest(search=stock.isin)
    )

    assert [transaction.ref for transaction in transactions] == ["stock"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("options", "expected_indices"),
    [
        ({}, [5, 4, 3, 2, 1, 0]),
        ({"sort_by": "date", "sort_order": "desc"}, [5, 4, 3, 2, 1, 0]),
        ({"sort_by": "date", "sort_order": "asc"}, [0, 1, 2, 3, 4, 5]),
        ({"sort_by": "amount"}, [2, 0, 4, 3, 1, 5]),
        ({"sort_by": "amount", "sort_order": "desc"}, [2, 0, 4, 3, 1, 5]),
        ({"sort_by": "amount", "sort_order": "asc"}, [5, 1, 3, 4, 0, 2]),
        ({"page": 2, "limit": 2}, [3, 2]),
        ({"sort_order": "asc", "page": 2, "limit": 2}, [2, 3]),
        ({"sort_by": "amount", "page": 2, "limit": 2}, [4, 3]),
        ({"sort_by": "amount", "sort_order": "asc", "page": 2, "limit": 2}, [3, 4]),
        (
            {"sort_by": "amount", "types": [TxType.BUY], "limit": 2},
            [2, 0],
        ),
    ],
)
async def test_get_by_filters_sorts_before_pagination(
    sortable_transactions, options, expected_indices
):
    transactions = await sortable_transactions.get_by_filters(
        TransactionQueryRequest(**options)
    )

    assert [tx.ref for tx in transactions] == [
        f"tx-{index}" for index in expected_indices
    ]


@pytest.mark.parametrize(
    "options",
    [
        {"sort_by": "name"},
        {"sort_by": "amount; DROP TABLE account_transactions"},
        {"sort_order": "ascending"},
        {"sort_order": "desc; DROP TABLE account_transactions"},
    ],
)
def test_transaction_query_rejects_invalid_sorting(options):
    with pytest.raises(ValidationError):
        TransactionQueryRequest(**options)


@pytest.mark.asyncio
async def test_get_all_filters_by_date_range_and_skips_unneeded_tables(setup):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Bank",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    connection.commit()

    acc_early = AccountTx(
        id=uuid4(),
        ref="acc-early",
        name="Early",
        amount=Dezimal(10),
        currency="EUR",
        type=TxType.INFLOW,
        date=datetime(2026, 1, 9, 23, 59, 59, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.MANUAL,
        product_type=ProductType.ACCOUNT,
        fees=Dezimal(0),
        retentions=Dezimal(0),
    )
    acc_start = replace(
        acc_early,
        id=uuid4(),
        ref="acc-start",
        date=datetime(2026, 1, 10, 0, 0, 0, tzinfo=tzlocal()),
    )
    acc_end = replace(
        acc_early,
        id=uuid4(),
        ref="acc-end",
        date=datetime(2026, 1, 20, 23, 59, 59, tzinfo=tzlocal()),
    )
    acc_late = replace(
        acc_early,
        id=uuid4(),
        ref="acc-late",
        date=datetime(2026, 1, 21, 0, 0, 0, tzinfo=tzlocal()),
    )
    stock_in = StockTx(
        id=uuid4(),
        ref="stk-in",
        name="Stock in range",
        amount=Dezimal(100),
        currency="EUR",
        type=TxType.BUY,
        date=datetime(2026, 1, 15, 14, 30, 0, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.MANUAL,
        product_type=ProductType.STOCK_ETF,
        shares=Dezimal(1),
        price=Dezimal(100),
        fees=Dezimal(0),
        retentions=Dezimal(0),
    )
    fund_in = FundTx(
        id=uuid4(),
        ref="fnd-in",
        name="Fund in range",
        amount=Dezimal(200),
        currency="EUR",
        type=TxType.BUY,
        date=datetime(2026, 1, 18, 9, 0, 0, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.MANUAL,
        product_type=ProductType.FUND,
        isin="IE00B4L5Y983",
        shares=Dezimal(2),
        price=Dezimal(100),
        fees=Dezimal(0),
        retentions=Dezimal(0),
        net_amount=Dezimal(200),
    )
    await repository.save(
        Transactions(
            account=[acc_early, acc_start, acc_end, acc_late],
            investment=[stock_in, fund_in],
        )
    )

    bounded = await repository.get_all(
        from_date=date(2026, 1, 10),
        to_date=date(2026, 1, 20),
    )
    assert [tx.ref for tx in bounded.account] == ["acc-start", "acc-end"]
    assert [tx.ref for tx in bounded.investment] == ["stk-in", "fnd-in"]

    statements = []
    connection.set_trace_callback(statements.append)
    try:
        only_account = await repository.get_all(
            from_date=date(2026, 1, 10),
            to_date=date(2026, 1, 20),
            product_types=[ProductType.ACCOUNT],
        )
    finally:
        connection.set_trace_callback(None)
    assert [tx.ref for tx in only_account.account] == ["acc-start", "acc-end"]
    assert only_account.investment == []
    assert not any("FROM investment_transactions" in s for s in statements)

    statements.clear()
    connection.set_trace_callback(statements.append)
    try:
        only_stock = await repository.get_all(
            from_date=date(2026, 1, 10),
            to_date=date(2026, 1, 20),
            product_types=[ProductType.STOCK_ETF],
        )
    finally:
        connection.set_trace_callback(None)
    assert only_stock.account == []
    assert [tx.ref for tx in only_stock.investment] == ["stk-in"]
    assert not any("FROM account_transactions" in s for s in statements)


@pytest.mark.asyncio
async def test_rename_investments_only_touches_the_given_account(setup):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Crowdlending",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    account_id, other_account_id = uuid4(), uuid4()
    for id_ in (account_id, other_account_id):
        connection.execute("INSERT INTO entity_accounts (id) VALUES (?)", (str(id_),))
    connection.commit()

    def movement(ref, owner):
        return RealEstateCFTx(
            id=uuid4(),
            ref=ref,
            name="Old name",
            amount=Dezimal(100),
            currency="EUR",
            type=TxType.INVESTMENT,
            date=datetime(2026, 1, 1, tzinfo=tzlocal()),
            entity=entity,
            source=DataSource.REAL,
            product_type=ProductType.REAL_ESTATE_CF,
            fees=Dezimal(0),
            retentions=Dezimal(0),
            net_amount=Dezimal(100),
            entity_account_id=owner,
        )

    renamed = movement("a", account_id)
    untouched = [movement("b", account_id), movement("a", other_account_id)]
    await repository.save(Transactions(investment=[renamed, *untouched]))

    await repository.rename_investments(account_id, {"a": "New name", "missing": "X"})

    stored = (await repository.get_by_entity(entity.id)).investment
    assert {tx.id: tx.name for tx in stored} == {
        renamed.id: "New name",
        **{tx.id: "Old name" for tx in untouched},
    }


def _unread(product_type, *read):
    return UnreadProduct(product_type, RuntimeError(), set(read))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("conditions", "left"),
    [
        ({}, []),
        ({"only_refs": set()}, ["a", "b", "c"]),
        ({"only_refs": {"a", "c", "unknown"}}, ["b"]),
        ({"unread": [_unread(ProductType.REAL_ESTATE_CF)]}, ["a", "b"]),
        ({"unread": [_unread(ProductType.REAL_ESTATE_CF, "a")]}, ["b"]),
        ({"unread": [_unread(ProductType.ALTERNATIVE)]}, []),
        (
            {
                "unread": [
                    _unread(ProductType.ALTERNATIVE),
                    _unread(ProductType.REAL_ESTATE_CF, "b"),
                ],
                "only_refs": {"b", "c"},
            },
            ["a"],
        ),
    ],
)
async def test_deletes_the_transactions_of_an_account(setup, conditions, left):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Broker",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    account_id, other_account_id = uuid4(), uuid4()
    for id_ in (account_id, other_account_id):
        connection.execute("INSERT INTO entity_accounts (id) VALUES (?)", (str(id_),))
    connection.commit()
    common = dict(
        amount=Dezimal(100),
        currency="EUR",
        date=datetime(2026, 1, 1, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.REAL,
        fees=Dezimal(0),
        retentions=Dezimal(0),
        net_amount=Dezimal(100),
    )

    def order(ref, owner):
        return RealEstateCFTx(
            id=uuid4(),
            ref=ref,
            name=ref,
            type=TxType.INVESTMENT,
            product_type=ProductType.REAL_ESTATE_CF,
            entity_account_id=owner,
            **common,
        )

    movement = AccountTx(
        id=uuid4(),
        ref="c",
        name="c",
        type=TxType.INFLOW,
        product_type=ProductType.ACCOUNT,
        entity_account_id=account_id,
        **common,
    )
    await repository.save(
        Transactions(
            investment=[
                order("a", account_id),
                order("b", account_id),
                order("a", other_account_id),
            ],
            account=[movement],
        )
    )

    await repository.delete_by_entity_account_id(account_id, **conditions)

    assert await repository.get_refs_by_entity_account(account_id) == set(left)
    assert await repository.get_refs_by_entity_account(other_account_id) == {"a"}


@pytest.mark.asyncio
@pytest.mark.parametrize("is_estimated", [True, False])
async def test_keeps_whether_the_withholding_was_worked_out(setup, is_estimated):
    repository, connection = setup
    entity = Entity(
        id=uuid4(),
        name="Crowdlending",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )
    connection.execute(
        "INSERT INTO entities (id, name, type, origin) VALUES (?, ?, ?, ?)",
        (str(entity.id), entity.name, entity.type.value, entity.origin.value),
    )
    connection.commit()
    interest = {
        "name": "Interest",
        "amount": Dezimal(100),
        "currency": "EUR",
        "type": TxType.INTEREST,
        "date": datetime(2026, 1, 1, tzinfo=tzlocal()),
        "entity": entity,
        "source": DataSource.REAL,
        "fees": Dezimal(0),
        "retentions": Dezimal(19),
        "retentions_estimated": is_estimated,
        "net_amount": Dezimal(81),
    }
    await repository.save(
        Transactions(
            investment=[
                RealEstateCFTx(
                    **interest,
                    id=uuid4(),
                    ref="project",
                    product_type=ProductType.REAL_ESTATE_CF,
                )
            ],
            account=[
                AccountTx(
                    **interest,
                    id=uuid4(),
                    ref="account",
                    product_type=ProductType.ACCOUNT,
                )
            ],
        )
    )

    stored = await repository.get_by_entity(entity.id)
    listed = await repository.get_by_filters(TransactionQueryRequest())

    for txs in ([*stored.investment, *stored.account], listed):
        assert [tx.retentions_estimated for tx in txs] == [is_estimated] * 2
