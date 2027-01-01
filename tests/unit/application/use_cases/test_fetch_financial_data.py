from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from dateutil.tz import tzlocal
import pytest

from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.position_port import PositionPort
from application.use_cases.fetch_financial_data import (
    FetchFinancialDataImpl,
    handle_cooldown,
    split_features_by_cooldown,
)
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType, Feature
from domain.entity_account import EntityAccount
from domain.entity_login import (
    EntityLoginResult,
    EntitySession,
    LoginConfirmationType,
    LoginResultCode,
    TwoFactor,
)
from domain.exception.exceptions import EntityAccessBlocked
from domain.fetch_pointer import FetchPointer, FetchPointerContext
from domain.fetch_record import DataSource, FetchRecord
from domain.settings import (
    AccountAssetConfig,
    AccountExclusion,
    AssetConfig,
    CryptoAssetConfig,
    PartialSettings,
)
from domain.fetch_result import (
    FetchOptions,
    FetchRequest,
    FetchResultCode,
    FetchStage,
)
from domain.global_position import (
    EquityType,
    Account,
    AccountType,
    Accounts,
    FundPortfolio,
    FundPortfolios,
    GlobalPosition,
    InstallmentFrequency,
    InterestType,
    Loan,
    LoanType,
    Loans,
    PartialPosition,
    ProductType,
    UnreadProduct,
)
from domain.loan_calculator import LoanCalculationParams, LoanCalculationResult
from domain.native_entities import (
    CAJAMAR,
    ING,
    MY_INVESTOR,
    SEGO,
    TRADE_REPUBLIC,
    UNICAJA,
    URBANITAE,
)
from domain.public_keychain import PublicKeychain
from domain.stock_identity import StockCorrection, StockIdentity
from domain.transactions import AccountTx, RealEstateCFTx, Transactions, TxType
from infrastructure.config.base_config import BASE_CONFIG


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "features",
    [
        [Feature.POSITION],
        [Feature.TRANSACTIONS],
        [Feature.POSITION, Feature.TRANSACTIONS],
    ],
)
@pytest.mark.parametrize("deep", [False, True])
async def test_exclusions_filter_use_case_results_without_changing_fetcher_calls(
    features, deep
):
    uc, position_port, *_ = _build_use_case()
    uc._config_port.load_sections.return_value = PartialSettings(
        assets=AssetConfig(
            crypto=CryptoAssetConfig(),
            accounts=AccountAssetConfig(
                [AccountExclusion(type="IBAN", value="ES1234")]
            ),
        )
    )
    position_port.get_latest_real_position_id.return_value = None
    uc._transaction_port.get_refs_by_entity_account.return_value = set()
    uc._transaction_label_port.get_classifications_by_entity_account.return_value = {}
    account_id = uuid4()
    entity = _make_entity()
    position = GlobalPosition(
        id=uuid4(),
        entity=entity,
        products={
            ProductType.ACCOUNT: Accounts([_make_account()]),
        },
    )
    movement = AccountTx(
        id=uuid4(),
        ref="excluded",
        name="Movement",
        amount=Dezimal(10),
        currency="EUR",
        type=TxType.INFLOW,
        date=datetime.now(tzlocal()),
        entity=entity,
        source=DataSource.REAL,
        product_type=ProductType.ACCOUNT,
        fees=Dezimal(0),
        retentions=Dezimal(0),
        iban=" es12 34 ",
    )
    fetcher = MagicMock()
    fetcher.global_position = AsyncMock(return_value=position)
    fetcher.transactions = AsyncMock(return_value=Transactions(account=[movement]))
    fetcher.close = AsyncMock()
    options = FetchOptions(deep=deep)
    result = await uc.get_data(entity, features, fetcher, options, account_id)
    assert result.code == FetchResultCode.COMPLETED
    uc._config_port.load_sections.assert_awaited_once()
    if Feature.POSITION in features:
        fetcher.global_position.assert_awaited_once_with()
        assert result.data.position.products[ProductType.ACCOUNT].entries == []
        position_port.save.assert_awaited_once_with(position)
    else:
        fetcher.global_position.assert_not_called()
    if Feature.TRANSACTIONS in features:
        fetcher.transactions.assert_awaited_once_with({} if deep else set(), options)
        assert result.data.transactions.account == []
        uc._transaction_labeler.classify.assert_not_called()
        if deep:
            uc._transaction_port.delete_by_entity_account_id.assert_awaited_once_with(
                account_id
            )
        else:
            uc._transaction_port.delete_by_entity_account_id.assert_not_called()


@pytest.mark.asyncio
async def test_old_transaction_continuation_filters_results_in_use_case():
    uc, *_ = _build_use_case()
    uc._config_port.load_sections.return_value = PartialSettings(
        assets=AssetConfig(
            crypto=CryptoAssetConfig(),
            accounts=AccountAssetConfig(
                [AccountExclusion(type="IBAN", value="ES1234")]
            ),
        )
    )
    uc._transaction_port.get_refs_by_entity_account.return_value = set()
    fetcher = MagicMock()
    fetcher.confirm_old_txs_code = AsyncMock(
        return_value=EntityLoginResult(LoginResultCode.CREATED)
    )
    fetcher.request_old_txs_code = AsyncMock(return_value=None)
    fetcher.transactions = AsyncMock(
        return_value=Transactions(
            account=[
                AccountTx(
                    id=uuid4(),
                    ref="old",
                    name="Old",
                    amount=Dezimal(10),
                    currency="EUR",
                    type=TxType.INFLOW,
                    date=datetime.now(tzlocal()),
                    entity=MY_INVESTOR,
                    source=DataSource.REAL,
                    product_type=ProductType.ACCOUNT,
                    fees=Dezimal(0),
                    retentions=Dezimal(0),
                    iban="ES1234",
                )
            ]
        )
    )
    fetcher.close = AsyncMock()
    uc._entity_fetchers[MY_INVESTOR] = fetcher
    options = FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS)
    result = await uc._fetch_two_factor_old_txs(
        MY_INVESTOR, TwoFactor(code="1234"), options, uuid4()
    )
    assert result.data.transactions.account == []
    uc._transaction_port.delete_by_entity_account_id.assert_not_called()


class TestStoredInvestmentTxs:
    @staticmethod
    def _movement(ref, account_id, name="Old"):
        return RealEstateCFTx(
            id=uuid4(),
            ref=ref,
            name=name,
            amount=Dezimal(100),
            currency="EUR",
            type=TxType.INVESTMENT,
            date=datetime.now(tzlocal()),
            entity=URBANITAE,
            source=DataSource.REAL,
            product_type=ProductType.REAL_ESTATE_CF,
            fees=Dezimal(0),
            retentions=Dezimal(0),
            entity_account_id=account_id,
        )

    async def _run(self, *, uses_stored, deep=False, renamed=None):
        uc, *_ = _build_use_case()
        account_id = uuid4()
        own = self._movement("own", account_id)
        port = uc._transaction_port
        port.get_refs_by_entity_account.return_value = {"own"}
        port.get_by_entity.return_value = Transactions(
            investment=[own, self._movement("other", uuid4())]
        )
        uc._transaction_label_port.get_classifications_by_entity_account.return_value = {}
        fetcher = MagicMock(uses_stored_investment_txs=uses_stored)
        fetcher.transactions = AsyncMock(
            return_value=Transactions(investment=[], renamed_investments=renamed or {})
        )
        await uc._fetch_and_store_transactions(
            URBANITAE, fetcher, FetchOptions(deep=deep), account_id
        )
        return port, fetcher.transactions.await_args.args[1], account_id, own

    @pytest.mark.asyncio
    async def test_gives_the_movements_of_that_account_when_asked(self):
        _, options, _, own = await self._run(uses_stored=True)

        assert options.stored_investment_txs == [own]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("uses_stored", "deep"), [(False, False), (True, True)])
    async def test_does_not_load_them_otherwise(self, uses_stored, deep):
        port, options, *_ = await self._run(uses_stored=uses_stored, deep=deep)

        assert options.stored_investment_txs == []
        port.get_by_entity.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_full_read_that_missed_something_only_replaces_what_it_read(self):
        uc, *_ = _build_use_case()
        account_id = uuid4()
        uc._transaction_label_port.get_classifications_by_entity_account.return_value = {}
        fetcher = MagicMock(uses_stored_investment_txs=False)
        fetcher.transactions = AsyncMock(
            return_value=Transactions(
                investment=[self._movement("read", account_id)], incomplete=True
            )
        )

        await uc._fetch_and_store_transactions(
            URBANITAE, fetcher, FetchOptions(deep=True), account_id
        )

        uc._transaction_port.delete_by_entity_account_id.assert_awaited_once_with(
            account_id, only_refs={"read"}
        )
        uc._transaction_port.save.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_applies_renames(self):
        port, _, account_id, _ = await self._run(
            uses_stored=True, renamed={"own": "New"}
        )

        port.rename_investments.assert_awaited_once_with(account_id, {"own": "New"})

    @pytest.mark.asyncio
    async def test_skips_renames_when_nothing_changed(self):
        port, *_ = await self._run(uses_stored=True)

        port.rename_investments.assert_not_awaited()


# ---------------------------------------------------------------------------
# Factory helpers
# ---------------------------------------------------------------------------


def _build_use_case(error_reporter=None):
    position_port = AsyncMock(spec=PositionPort)
    loan_calculator = AsyncMock(spec=LoanCalculatorPort)

    real_estate_port = AsyncMock()

    transaction_handler_port = MagicMock()
    tx_ctx = MagicMock()
    tx_ctx.__aenter__ = AsyncMock(return_value=None)
    tx_ctx.__aexit__ = AsyncMock(return_value=None)
    transaction_handler_port.start = MagicMock(return_value=tx_ctx)
    config_port = AsyncMock()
    config_port.load_sections.return_value = BASE_CONFIG

    uc = FetchFinancialDataImpl(
        position_port=position_port,
        auto_contr_port=AsyncMock(),
        transaction_port=AsyncMock(),
        historic_port=AsyncMock(),
        entity_fetchers={},
        config_port=config_port,
        credentials_port=AsyncMock(),
        sessions_port=AsyncMock(),
        last_fetches_port=AsyncMock(),
        crypto_asset_registry_port=AsyncMock(),
        crypto_asset_info_provider=AsyncMock(),
        transaction_handler_port=transaction_handler_port,
        keychain_loader=AsyncMock(),
        entity_account_port=AsyncMock(),
        loan_calculator=loan_calculator,
        real_estate_port=real_estate_port,
        feature_flag_port=MagicMock(get_all=MagicMock(return_value={})),
        error_reporter=error_reporter,
        fetch_pointers_port=AsyncMock(),
        transaction_label_port=AsyncMock(),
        transaction_labeler=AsyncMock(),
        stock_identity_port=AsyncMock(get_by_entity=AsyncMock(return_value=[])),
    )
    return uc, position_port, loan_calculator, real_estate_port


def _make_entity(id=None):
    return Entity(
        id=id or uuid4(),
        name="Test Entity",
        natural_id="test",
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )


def _make_account(id=None, iban="ES1234"):
    return Account(
        id=id or uuid4(),
        total=Dezimal(1000),
        currency="EUR",
        type=AccountType.CHECKING,
        iban=iban,
    )


def _make_portfolio(id=None, name="Portfolio"):
    return FundPortfolio(
        id=id or uuid4(),
        name=name,
        currency="EUR",
    )


def _make_loan(
    id=None,
    installment_interests=None,
    interest_rate=Dezimal("0.03"),
    interest_type=InterestType.FIXED,
    euribor_rate=None,
    fixed_years=None,
    fixed_interest_rate=None,
    installment_frequency=InstallmentFrequency.MONTHLY,
    creation=date(2020, 1, 15),
    maturity=date(2050, 1, 15),
):
    return Loan(
        id=id or uuid4(),
        type=LoanType.MORTGAGE,
        currency="EUR",
        current_installment=Dezimal(500),
        interest_rate=interest_rate,
        loan_amount=Dezimal(100000),
        creation=creation,
        maturity=maturity,
        principal_outstanding=Dezimal(80000),
        interest_type=interest_type,
        installment_frequency=installment_frequency,
        installment_interests=installment_interests,
        fixed_interest_rate=fixed_interest_rate,
        euribor_rate=euribor_rate,
        fixed_years=fixed_years,
    )


def _make_position(products=None):
    return GlobalPosition(
        id=uuid4(),
        entity=_make_entity(),
        products=products or {},
    )


# ---------------------------------------------------------------------------
# TestMigrateStaleReferences
# ---------------------------------------------------------------------------


class TestMigrateStaleReferences:
    @pytest.mark.asyncio
    async def test_no_old_position_skips(self):
        uc, position_port, _, _ = _build_use_case()
        position = _make_position()

        await uc._migrate_stale_references(None, position)

        position_port.get_account_iban_index.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_account_iban_match_changed_id(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()
        old_acc_id = uuid4()
        new_acc_id = uuid4()

        position_port.get_account_iban_index.return_value = {old_acc_id: "ES1234"}
        position_port.get_portfolio_name_index.return_value = {}

        new_account = _make_account(id=new_acc_id, iban="ES1234")
        position = _make_position(
            products={ProductType.ACCOUNT: Accounts(entries=[new_account])}
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_awaited_once_with(
            {old_acc_id: new_acc_id}, {}
        )

    @pytest.mark.asyncio
    async def test_portfolio_name_match_changed_id(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()
        old_pf_id = uuid4()
        new_pf_id = uuid4()

        position_port.get_account_iban_index.return_value = {}
        position_port.get_portfolio_name_index.return_value = {old_pf_id: "My PF"}

        new_portfolio = _make_portfolio(id=new_pf_id, name="My PF")
        position = _make_position(
            products={
                ProductType.FUND_PORTFOLIO: FundPortfolios(entries=[new_portfolio])
            }
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_awaited_once_with(
            {}, {old_pf_id: new_pf_id}
        )

    @pytest.mark.asyncio
    async def test_no_matching_ibans_no_migration(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()

        position_port.get_account_iban_index.return_value = {uuid4(): "ES9999"}
        position_port.get_portfolio_name_index.return_value = {}

        new_account = _make_account(iban="ES0000")
        position = _make_position(
            products={ProductType.ACCOUNT: Accounts(entries=[new_account])}
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_same_id_same_iban_no_migration(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()
        same_id = uuid4()

        position_port.get_account_iban_index.return_value = {same_id: "ES1234"}
        position_port.get_portfolio_name_index.return_value = {}

        new_account = _make_account(id=same_id, iban="ES1234")
        position = _make_position(
            products={ProductType.ACCOUNT: Accounts(entries=[new_account])}
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_partial_account_match(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()
        old_id1, old_id2 = uuid4(), uuid4()
        new_id1 = uuid4()

        position_port.get_account_iban_index.return_value = {
            old_id1: "ES1234",
            old_id2: "ES5678",
        }
        position_port.get_portfolio_name_index.return_value = {}

        new_account = _make_account(id=new_id1, iban="ES1234")
        position = _make_position(
            products={ProductType.ACCOUNT: Accounts(entries=[new_account])}
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_awaited_once_with(
            {old_id1: new_id1}, {}
        )

    @pytest.mark.asyncio
    async def test_both_accounts_and_portfolios_migrated(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()
        old_acc_id, new_acc_id = uuid4(), uuid4()
        old_pf_id, new_pf_id = uuid4(), uuid4()

        position_port.get_account_iban_index.return_value = {old_acc_id: "ES1234"}
        position_port.get_portfolio_name_index.return_value = {old_pf_id: "PF1"}

        new_account = _make_account(id=new_acc_id, iban="ES1234")
        new_portfolio = _make_portfolio(id=new_pf_id, name="PF1")
        position = _make_position(
            products={
                ProductType.ACCOUNT: Accounts(entries=[new_account]),
                ProductType.FUND_PORTFOLIO: FundPortfolios(entries=[new_portfolio]),
            }
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_awaited_once_with(
            {old_acc_id: new_acc_id}, {old_pf_id: new_pf_id}
        )

    @pytest.mark.asyncio
    async def test_old_has_accounts_new_has_none(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()

        position_port.get_account_iban_index.return_value = {uuid4(): "ES1234"}
        position_port.get_portfolio_name_index.return_value = {}

        position = _make_position(products={})

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_blank_iban_skipped(self):
        uc, position_port, _, _ = _build_use_case()
        old_pos_id = uuid4()

        position_port.get_account_iban_index.return_value = {uuid4(): "  "}
        position_port.get_portfolio_name_index.return_value = {}

        new_account = _make_account(iban="  ")
        position = _make_position(
            products={ProductType.ACCOUNT: Accounts(entries=[new_account])}
        )

        await uc._migrate_stale_references(old_pos_id, position)

        position_port.migrate_references.assert_not_awaited()


class TestExecute:
    def test_fetch_lock_is_scoped_to_entity_account(self):
        uc, _, _, _ = _build_use_case()
        first_account_id = uuid4()
        second_account_id = uuid4()

        assert uc._get_lock(first_account_id) is not uc._get_lock(second_account_id)
        assert uc._get_lock(first_account_id) is uc._get_lock(first_account_id)

    @pytest.mark.asyncio
    async def test_login_required_clears_stored_session(self):
        uc, _, _, _ = _build_use_case()
        account_id = uuid4()
        account = EntityAccount(
            id=account_id,
            entity_id=TRADE_REPUBLIC.id,
            created_at=datetime.now(tzlocal()),
        )
        fetcher = AsyncMock()
        fetcher.login.return_value = EntityLoginResult(LoginResultCode.LOGIN_REQUIRED)

        uc._entity_account_port.get_by_id.return_value = account
        uc._last_fetches_port.get_by_entity_account_id.return_value = []
        uc._credentials_port.get.return_value = {
            "phone": "+49123456789",
            "password": "1234",
        }
        uc._sessions_port.get.return_value = EntitySession(
            creation=datetime.now(tzlocal()),
            expiration=None,
            payload={"cookies": []},
        )
        uc._keychain_loader.load.return_value = PublicKeychain({})
        uc._entity_fetchers[TRADE_REPUBLIC] = fetcher

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.POSITION],
            )
        )

        assert result.code == FetchResultCode.LOGIN_REQUIRED
        uc._sessions_port.delete.assert_awaited_once_with(account_id)
        uc._credentials_port.update_expiration.assert_awaited_once()


# ---------------------------------------------------------------------------
# TestEnrichLoans
# ---------------------------------------------------------------------------


class TestEnrichLoans:
    @pytest.mark.asyncio
    async def test_missing_interests_enriched(self):
        uc, _, loan_calculator, _ = _build_use_case()
        loan = _make_loan(installment_interests=None)
        result = LoanCalculationResult(
            current_installment_payment=Dezimal(510),
            current_installment_interests=Dezimal(200),
            principal_outstanding=Dezimal(79500),
        )
        loan_calculator.calculate.return_value = result
        position = _make_position(products={ProductType.LOAN: Loans(entries=[loan])})

        await uc._enrich_loans(position)

        assert loan.installment_interests == Dezimal(200)
        loan_calculator.calculate.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_existing_interests_skipped(self):
        uc, _, loan_calculator, _ = _build_use_case()
        loan = _make_loan(installment_interests=Dezimal(150))
        position = _make_position(products={ProductType.LOAN: Loans(entries=[loan])})

        await uc._enrich_loans(position)

        loan_calculator.calculate.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_mix_only_missing_enriched(self):
        uc, _, loan_calculator, _ = _build_use_case()
        loan_with = _make_loan(installment_interests=Dezimal(150))
        loan_without = _make_loan(installment_interests=None)
        result = LoanCalculationResult(
            current_installment_payment=Dezimal(510),
            current_installment_interests=Dezimal(200),
            principal_outstanding=Dezimal(79500),
        )
        loan_calculator.calculate.return_value = result
        position = _make_position(
            products={ProductType.LOAN: Loans(entries=[loan_with, loan_without])}
        )

        await uc._enrich_loans(position)

        assert loan_calculator.calculate.await_count == 1
        assert loan_without.installment_interests == Dezimal(200)
        assert loan_with.installment_interests == Dezimal(150)

    @pytest.mark.asyncio
    async def test_calculator_exception_swallowed(self):
        uc, _, loan_calculator, _ = _build_use_case()
        loan = _make_loan(installment_interests=None)
        loan_calculator.calculate.side_effect = RuntimeError("boom")
        position = _make_position(products={ProductType.LOAN: Loans(entries=[loan])})

        await uc._enrich_loans(position)

        assert loan.installment_interests is None

    @pytest.mark.asyncio
    async def test_empty_loans_no_calls(self):
        uc, _, loan_calculator, _ = _build_use_case()
        position = _make_position(products={ProductType.LOAN: Loans(entries=[])})

        await uc._enrich_loans(position)

        loan_calculator.calculate.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_loan_product_returns_early(self):
        uc, _, loan_calculator, _ = _build_use_case()
        position = _make_position(products={})

        await uc._enrich_loans(position)

        loan_calculator.calculate.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_correct_params_passed(self):
        uc, _, loan_calculator, _ = _build_use_case()
        loan = _make_loan(
            interest_rate=Dezimal("0.025"),
            interest_type=InterestType.VARIABLE,
            euribor_rate=Dezimal("0.015"),
            fixed_years=5,
            fixed_interest_rate=Dezimal("0.02"),
            installment_frequency=InstallmentFrequency.QUARTERLY,
            creation=date(2020, 6, 1),
            maturity=date(2045, 6, 1),
        )
        result = LoanCalculationResult(
            current_installment_payment=Dezimal(510),
            current_installment_interests=Dezimal(200),
            principal_outstanding=Dezimal(79500),
        )
        loan_calculator.calculate.return_value = result
        position = _make_position(products={ProductType.LOAN: Loans(entries=[loan])})

        await uc._enrich_loans(position)

        expected_params = LoanCalculationParams(
            loan_amount=None,
            interest_rate=loan.interest_rate,
            interest_type=loan.interest_type,
            euribor_rate=loan.euribor_rate,
            fixed_years=loan.fixed_years,
            start=loan.creation,
            end=loan.maturity,
            principal_outstanding=loan.principal_outstanding,
            fixed_interest_rate=loan.fixed_interest_rate,
            installment_frequency=loan.installment_frequency,
        )
        loan_calculator.calculate.assert_awaited_once_with(expected_params)


# ---------------------------------------------------------------------------
# TestSyncLinkedLoanFlows
# ---------------------------------------------------------------------------


class TestSyncLinkedLoanFlows:
    @pytest.mark.asyncio
    async def test_sync_called_for_each_loan(self):
        uc, _, _, real_estate_port = _build_use_case()
        loan1 = _make_loan()
        loan2 = _make_loan()
        position = _make_position(
            products={ProductType.LOAN: Loans(entries=[loan1, loan2])}
        )

        await uc._sync_linked_loan_flows(position)

        assert real_estate_port.sync_linked_loan_flows.await_count == 2
        real_estate_port.sync_linked_loan_flows.assert_any_await(loan1)
        real_estate_port.sync_linked_loan_flows.assert_any_await(loan2)

    @pytest.mark.asyncio
    async def test_sync_not_called_when_no_loan_product(self):
        uc, _, _, real_estate_port = _build_use_case()
        position = _make_position(products={})

        await uc._sync_linked_loan_flows(position)

        real_estate_port.sync_linked_loan_flows.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_sync_not_called_when_empty_loans(self):
        uc, _, _, real_estate_port = _build_use_case()
        position = _make_position(products={ProductType.LOAN: Loans(entries=[])})

        await uc._sync_linked_loan_flows(position)

        real_estate_port.sync_linked_loan_flows.assert_not_awaited()


def _saved_features(uc):
    features = []
    for call in uc._last_fetches_port.save.await_args_list:
        for record in call.args[0]:
            features.append(record.feature)
    return features


def _make_account_tx(entity):
    return AccountTx(
        id=uuid4(),
        ref="TX-001",
        name="Transfer",
        amount=Dezimal("100"),
        currency="EUR",
        type=TxType.TRANSFER_IN,
        date=datetime.now(tzlocal()),
        entity=entity,
        source=DataSource.REAL,
        product_type=ProductType.ACCOUNT,
        fees=Dezimal("0"),
        retentions=Dezimal("0"),
    )


class TestPartialFailureReporting:
    @pytest.mark.asyncio
    async def test_swallowed_feature_failure_is_reported(self):
        reporter = MagicMock()
        uc, position_port, _, _ = _build_use_case(error_reporter=reporter)
        entity = TRADE_REPUBLIC
        error = RuntimeError("txs boom")
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=_make_position())
        fetcher.transactions = AsyncMock(side_effect=error)
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            uuid4(),
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        reporter.capture_exception.assert_called_once()
        reported_error, kwargs = (
            reporter.capture_exception.call_args.args[0],
            reporter.capture_exception.call_args.kwargs,
        )
        assert reported_error is error
        assert kwargs["tags"]["use_case"] == "fetch_financial_data"
        assert kwargs["tags"]["entity"] == entity.name
        assert kwargs["tags"]["feature"] == Feature.TRANSACTIONS.value

    @pytest.mark.asyncio
    async def test_all_features_failing_is_not_reported_twice(self):
        reporter = MagicMock()
        uc, _, _, _ = _build_use_case(error_reporter=reporter)
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=RuntimeError("pos boom"))

        with pytest.raises(RuntimeError):
            await uc.get_data(
                TRADE_REPUBLIC,
                [Feature.POSITION],
                fetcher,
                FetchOptions(),
                uuid4(),
            )

        reporter.capture_exception.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_reporter_does_not_break_partial_result(self):
        uc, position_port, _, _ = _build_use_case()
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=_make_position())
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)

        result = await uc.get_data(
            TRADE_REPUBLIC,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            uuid4(),
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED


class TestUnreadProducts:
    @staticmethod
    def _unread(product_type, *read):
        return UnreadProduct(product_type, RuntimeError("boom"), set(read))

    async def _run(
        self,
        features=(Feature.POSITION,),
        position_unread=(),
        txs_unread=(),
        txs_error=None,
    ):
        reporter = MagicMock()
        uc, position_port, *_ = _build_use_case(error_reporter=reporter)
        position_port.get_latest_real_position_id.return_value = None
        uc._transaction_port.get_refs_by_entity_account.return_value = set()
        position = PartialPosition(
            id=uuid4(),
            entity=SEGO,
            products={ProductType.ACCOUNT: Accounts([_make_account()])},
            unread=list(position_unread),
        )
        fetcher = MagicMock(uses_stored_investment_txs=False, close=AsyncMock())
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.transactions = AsyncMock(
            side_effect=txs_error, return_value=Transactions(unread=list(txs_unread))
        )
        result = await uc.get_data(
            SEGO, list(features), fetcher, FetchOptions(), uuid4()
        )
        return result, reporter, uc

    @pytest.mark.asyncio
    async def test_the_rest_is_saved_and_the_product_is_told(self):
        result, reporter, uc = await self._run(
            position_unread=[self._unread(ProductType.ALTERNATIVE)]
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details == {
            "completedFeatures": ["POSITION"],
            "failedProducts": ["ALTERNATIVE"],
        }
        uc._position_port.save.assert_awaited_once()
        assert _saved_features(uc) == [Feature.POSITION]
        tags = reporter.capture_exception.call_args.kwargs["tags"]
        assert tags["feature"] == "POSITION"
        assert tags["product"] == "ALTERNATIVE"

    @pytest.mark.asyncio
    async def test_each_product_is_told_once(self):
        result, reporter, _ = await self._run(
            features=(Feature.POSITION, Feature.TRANSACTIONS),
            position_unread=[self._unread(ProductType.ALTERNATIVE)],
            txs_unread=[
                self._unread(ProductType.ALTERNATIVE),
                self._unread(ProductType.REAL_ESTATE_CF),
            ],
        )

        assert result.details["failedProducts"] == ["ALTERNATIVE", "REAL_ESTATE_CF"]
        assert reporter.capture_exception.call_count == 3

    @pytest.mark.asyncio
    async def test_a_failed_feature_is_told_next_to_the_products(self):
        result, reporter, _ = await self._run(
            features=(Feature.POSITION, Feature.TRANSACTIONS),
            txs_error=RuntimeError("txs boom"),
            position_unread=[self._unread(ProductType.REAL_ESTATE_CF)],
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["failedFeatures"] == ["TRANSACTIONS"]
        assert result.details["failedProducts"] == ["REAL_ESTATE_CF"]
        assert reporter.capture_exception.call_count == 2

    @pytest.mark.asyncio
    async def test_nothing_unread_is_complete(self):
        result, reporter, _ = await self._run()

        assert result.code == FetchResultCode.COMPLETED
        assert "failedProducts" not in result.details
        reporter.capture_exception.assert_not_called()


class TestAccessBlocked:
    @pytest.mark.asyncio
    async def test_blocked_without_data_stops_and_returns_blocked(self):
        reporter = MagicMock()
        uc, _, _, _ = _build_use_case(error_reporter=reporter)
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=EntityAccessBlocked("blocked"))

        result = await uc.get_data(
            TRADE_REPUBLIC,
            [Feature.POSITION, Feature.AUTO_CONTRIBUTIONS, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            uuid4(),
        )

        assert result.code == FetchResultCode.BLOCKED
        fetcher.auto_contributions.assert_not_awaited()
        fetcher.transactions.assert_not_awaited()
        fetcher.close.assert_awaited_once()
        reporter.capture_exception.assert_not_called()
        assert _saved_features(uc) == []

    @pytest.mark.asyncio
    async def test_blocked_midway_keeps_completed_data(self):
        reporter = MagicMock()
        uc, position_port, _, _ = _build_use_case(error_reporter=reporter)
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=_make_position())
        fetcher.auto_contributions = AsyncMock(
            side_effect=EntityAccessBlocked("blocked")
        )
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)

        result = await uc.get_data(
            TRADE_REPUBLIC,
            [Feature.POSITION, Feature.AUTO_CONTRIBUTIONS, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            uuid4(),
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["blocked"] is True
        assert result.details["completedFeatures"] == [Feature.POSITION.value]
        assert result.details["failedFeatures"] == [
            Feature.AUTO_CONTRIBUTIONS.value,
            Feature.TRANSACTIONS.value,
        ]
        fetcher.transactions.assert_not_awaited()
        reporter.capture_exception.assert_not_called()
        assert _saved_features(uc) == [Feature.POSITION]

    @pytest.mark.asyncio
    async def test_blocked_login_maps_to_blocked(self):
        uc, _, _, _ = _build_use_case()
        account_id = uuid4()
        fetcher = await _prepare_logged_in_execute(uc, TRADE_REPUBLIC, account_id)
        fetcher.login.return_value = EntityLoginResult(LoginResultCode.BLOCKED)

        result = await uc.execute(
            FetchRequest(entity_account_id=account_id, features=[Feature.POSITION])
        )

        assert result.code == FetchResultCode.BLOCKED
        fetcher.global_position.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_blocked_old_txs_confirmation(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.confirm_old_txs_code = AsyncMock(
            side_effect=EntityAccessBlocked("blocked")
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=TwoFactor(process_id="ref-1"),
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == FetchResultCode.BLOCKED
        fetcher.close.assert_awaited_once()


class TestIsolatedFeaturePersist:
    @pytest.mark.asyncio
    async def test_position_saved_when_transactions_fail(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        position = _make_position()
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["failedFeatures"] == [Feature.TRANSACTIONS.value]
        assert result.details["completedFeatures"] == [Feature.POSITION.value]
        position_port.save.assert_awaited_once_with(position)
        uc._transaction_port.save.assert_not_awaited()
        uc._transaction_port.delete_by_entity_account_id.assert_not_awaited()
        assert _saved_features(uc) == [Feature.POSITION]

    @pytest.mark.asyncio
    async def test_transactions_saved_when_position_fails(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        txs = Transactions(account=[_make_account_tx(entity)], investment=[])
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=RuntimeError("pos boom"))
        fetcher.transactions = AsyncMock(return_value=txs)
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["failedFeatures"] == [Feature.POSITION.value]
        assert result.details["completedFeatures"] == [Feature.TRANSACTIONS.value]
        position_port.save.assert_not_awaited()
        uc._transaction_port.save.assert_awaited_once_with(txs)
        assert _saved_features(uc) == [Feature.TRANSACTIONS]

    @pytest.mark.asyncio
    async def test_auto_contributions_fail_does_not_block_position(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        position = _make_position()
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.auto_contributions = AsyncMock(side_effect=RuntimeError("contrib boom"))
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.AUTO_CONTRIBUTIONS],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["failedFeatures"] == [Feature.AUTO_CONTRIBUTIONS.value]
        assert result.details["completedFeatures"] == [Feature.POSITION.value]
        position_port.save.assert_awaited_once_with(position)
        uc._auto_contr_repository.save.assert_not_awaited()
        assert _saved_features(uc) == [Feature.POSITION]

    @pytest.mark.asyncio
    async def test_historic_fail_keeps_saved_transactions(self):
        uc, _, _, _ = _build_use_case()
        entity = URBANITAE
        txs = Transactions(account=[_make_account_tx(entity)], investment=[])
        fetcher = AsyncMock()
        fetcher.transactions = AsyncMock(return_value=txs)
        fetcher.historical_position = AsyncMock(side_effect=RuntimeError("hist boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.TRANSACTIONS, Feature.HISTORIC],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        assert result.details["failedFeatures"] == [Feature.HISTORIC.value]
        assert result.details["completedFeatures"] == [Feature.TRANSACTIONS.value]
        uc._transaction_port.save.assert_awaited_once_with(txs)
        uc._historic_port.save.assert_not_awaited()
        uc._historic_port.delete_by_entity_account_id.assert_not_awaited()
        assert _saved_features(uc) == [Feature.TRANSACTIONS]

    @pytest.mark.asyncio
    async def test_all_units_fail_reraises(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=RuntimeError("pos boom"))
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        account_id = uuid4()

        with pytest.raises(RuntimeError, match="txs boom"):
            await uc.get_data(
                entity,
                [Feature.POSITION, Feature.TRANSACTIONS],
                fetcher,
                FetchOptions(),
                account_id,
            )

        position_port.save.assert_not_awaited()
        uc._transaction_port.save.assert_not_awaited()
        uc._last_fetches_port.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_deep_delete_skipped_when_transactions_fail(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        position = _make_position()
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(deep=True),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        uc._transaction_port.delete_by_entity_account_id.assert_not_awaited()
        uc._transaction_port.get_refs_by_entity_account.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_historic_skipped_when_transactions_fail(self):
        uc, _, _, _ = _build_use_case()
        entity = URBANITAE
        fetcher = AsyncMock()
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        account_id = uuid4()

        with pytest.raises(RuntimeError, match="txs boom"):
            await uc.get_data(
                entity,
                [Feature.TRANSACTIONS, Feature.HISTORIC],
                fetcher,
                FetchOptions(),
                account_id,
            )

        fetcher.historical_position.assert_not_awaited()
        uc._historic_port.save.assert_not_awaited()
        fetcher.close.assert_awaited_once()


class TestFetcherCloseAfterFeatures:
    @pytest.mark.asyncio
    async def test_close_once_after_all_requested_features(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        position = _make_position()
        txs = Transactions(account=[_make_account_tx(entity)], investment=[])
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.auto_contributions = AsyncMock(return_value=None)
        fetcher.transactions = AsyncMock(return_value=txs)
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.AUTO_CONTRIBUTIONS, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_after_partial_failure(self):
        uc, position_port, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        position = _make_position()
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(return_value=position)
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        account_id = uuid4()

        result = await uc.get_data(
            entity,
            [Feature.POSITION, Feature.TRANSACTIONS],
            fetcher,
            FetchOptions(),
            account_id,
        )

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_when_all_features_fail(self):
        uc, _, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=RuntimeError("pos boom"))
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("txs boom"))
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
        account_id = uuid4()

        with pytest.raises(RuntimeError, match="txs boom"):
            await uc.get_data(
                entity,
                [Feature.POSITION, Feature.TRANSACTIONS],
                fetcher,
                FetchOptions(),
                account_id,
            )

        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_error_does_not_hide_feature_error(self):
        uc, _, _, _ = _build_use_case()
        entity = TRADE_REPUBLIC
        fetcher = AsyncMock()
        fetcher.global_position = AsyncMock(side_effect=RuntimeError("pos boom"))
        fetcher.close = AsyncMock(side_effect=RuntimeError("close boom"))
        account_id = uuid4()

        with pytest.raises(RuntimeError, match="pos boom"):
            await uc.get_data(
                entity,
                [Feature.POSITION],
                fetcher,
                FetchOptions(),
                account_id,
            )

        fetcher.close.assert_awaited_once()


async def _prepare_logged_in_execute(
    uc, entity, account_id, last_fetches=None, credentials=None
):
    account = EntityAccount(
        id=account_id,
        entity_id=entity.id,
        created_at=datetime.now(tzlocal()),
    )
    fetcher = AsyncMock()
    fetcher.login.return_value = EntityLoginResult(LoginResultCode.RESUMED)
    uc._entity_account_port.get_by_id.return_value = account
    uc._last_fetches_port.get_by_entity_account_id.return_value = last_fetches or []
    uc._credentials_port.get.return_value = credentials or {
        "phone": "+49123456789",
        "password": "1234",
    }
    uc._sessions_port.get.return_value = None
    uc._keychain_loader.load.return_value = PublicKeychain({})
    uc._entity_fetchers[entity] = fetcher
    return fetcher


class TestAuthenticatorLogin:
    @pytest.mark.asyncio
    async def test_preserves_authenticator_details_for_fetch(self):
        uc, _, _, _ = _build_use_case()
        account_id = uuid4()
        fetcher = await _prepare_logged_in_execute(uc, TRADE_REPUBLIC, account_id)
        fetcher.login.return_value = EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            confirmation_type=LoginConfirmationType.AUTHENTICATOR,
            process_id="auth-process",
            details={"pinLength": 6, "internal": "not returned"},
        )

        result = await uc.execute(
            FetchRequest(entity_account_id=account_id, features=[Feature.POSITION])
        )

        assert result.code == FetchResultCode.CODE_REQUESTED
        assert result.confirmation_type == LoginConfirmationType.AUTHENTICATOR
        assert result.details["processId"] == "auth-process"
        assert result.details["pinLength"] == 6
        assert "internal" not in result.details


class TestFetchPointers:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("entity", [MY_INVESTOR, ING])
    async def test_execute_loads_account_pointers_for_transaction_fetch(self, entity):
        uc, _, _, _ = _build_use_case()
        uc._fetch_pointers_port = AsyncMock()
        account_id = uuid4()
        pointer = FetchPointer(
            entity_id=entity.id,
            entity_account_id=account_id,
            key="fund_orders:security-account",
            threshold=date(2025, 1, 1),
        )
        uc._fetch_pointers_port.get_by_entity_account_id.return_value = [pointer]
        fetcher = await _prepare_logged_in_execute(
            uc,
            entity,
            account_id,
            credentials={name: "test-value" for name in entity.credentials_template},
        )
        fetcher.transactions = AsyncMock(
            return_value=Transactions(investment=[], account=[])
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        uc._fetch_pointers_port.get_by_entity_account_id.assert_awaited_once_with(
            account_id
        )
        options = fetcher.transactions.await_args.args[1]
        assert options.pointer_context.pointers[pointer.key] == pointer

    @pytest.mark.asyncio
    async def test_deep_transaction_fetch_resets_and_saves_pointers(self):
        uc, _, _, _ = _build_use_case()
        uc._fetch_pointers_port = AsyncMock()
        entity = TRADE_REPUBLIC
        account_id = uuid4()
        pointer = FetchPointer(
            entity_id=entity.id,
            entity_account_id=account_id,
            key="stock_orders:security-account",
            threshold=date(2025, 1, 1),
        )
        options = FetchOptions(
            deep=True,
            pointer_context=FetchPointerContext(
                entity_id=entity.id,
                entity_account_id=account_id,
                pointers={pointer.key: pointer},
            ),
        )
        fetcher = AsyncMock()
        fetcher.transactions = AsyncMock(
            return_value=Transactions(investment=[], account=[])
        )

        result = await uc.get_data(
            entity, [Feature.TRANSACTIONS], fetcher, options, account_id
        )

        assert result.code == FetchResultCode.COMPLETED
        uc._transaction_port.delete_by_entity_account_id.assert_awaited_once_with(
            account_id
        )
        uc._fetch_pointers_port.delete_by_entity_account_id.assert_awaited_once_with(
            account_id
        )
        uc._fetch_pointers_port.save.assert_awaited_once_with([pointer])

    @pytest.mark.asyncio
    async def test_failed_transaction_fetch_does_not_reset_pointers(self):
        uc, _, _, _ = _build_use_case()
        uc._fetch_pointers_port = AsyncMock()
        entity = TRADE_REPUBLIC
        account_id = uuid4()
        options = FetchOptions(
            deep=True,
            pointer_context=FetchPointerContext(
                entity_id=entity.id,
                entity_account_id=account_id,
            ),
        )
        fetcher = AsyncMock()
        fetcher.transactions = AsyncMock(side_effect=RuntimeError("fetch failed"))

        with pytest.raises(RuntimeError, match="fetch failed"):
            await uc.get_data(
                entity, [Feature.TRANSACTIONS], fetcher, options, account_id
            )

        uc._transaction_port.delete_by_entity_account_id.assert_not_awaited()
        uc._fetch_pointers_port.delete_by_entity_account_id.assert_not_awaited()
        uc._fetch_pointers_port.save.assert_not_awaited()


class TestPerFeatureCooldown:
    @pytest.mark.asyncio
    async def test_mixed_cooldown_fetches_pending_feature_only(self):
        uc, position_port, _, _ = _build_use_case()
        account_id = uuid4()
        txs = Transactions(account=[_make_account_tx(TRADE_REPUBLIC)], investment=[])
        recent = FetchRecord(
            entity_id=TRADE_REPUBLIC.id,
            feature=Feature.POSITION,
            date=datetime.now(tzlocal()),
            entity_account_id=account_id,
        )
        stale = FetchRecord(
            entity_id=TRADE_REPUBLIC.id,
            feature=Feature.TRANSACTIONS,
            date=datetime.now(tzlocal()) - timedelta(minutes=10),
            entity_account_id=account_id,
        )
        fetcher = await _prepare_logged_in_execute(
            uc, TRADE_REPUBLIC, account_id, last_fetches=[recent, stale]
        )
        fetcher.transactions = AsyncMock(return_value=txs)
        uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.POSITION, Feature.TRANSACTIONS],
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.global_position.assert_not_awaited()
        fetcher.transactions.assert_awaited_once()
        position_port.save.assert_not_awaited()
        uc._transaction_port.save.assert_awaited_once_with(txs)
        assert result.details["completedFeatures"] == [Feature.TRANSACTIONS.value]
        assert "failedFeatures" not in result.details

    @pytest.mark.asyncio
    async def test_all_requested_features_cooled_skips_login(self):
        uc, _, _, _ = _build_use_case()
        account_id = uuid4()
        recent_pos = FetchRecord(
            entity_id=TRADE_REPUBLIC.id,
            feature=Feature.POSITION,
            date=datetime.now(tzlocal()),
            entity_account_id=account_id,
        )
        recent_txs = FetchRecord(
            entity_id=TRADE_REPUBLIC.id,
            feature=Feature.TRANSACTIONS,
            date=datetime.now(tzlocal()),
            entity_account_id=account_id,
        )
        fetcher = await _prepare_logged_in_execute(
            uc, TRADE_REPUBLIC, account_id, last_fetches=[recent_pos, recent_txs]
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.POSITION, Feature.TRANSACTIONS],
            )
        )

        assert result.code == FetchResultCode.COOLDOWN
        fetcher.login.assert_not_awaited()
        assert "wait" in result.details
        assert "lastUpdate" in result.details


def _record(feature, age):
    return FetchRecord(
        entity_id=uuid4(),
        feature=feature,
        date=datetime.now(tzlocal()) - age,
    )


class TestCooldownElapsedDays:
    def test_handle_cooldown_ignores_fetch_from_days_ago(self):
        record = _record(Feature.POSITION, timedelta(days=21, minutes=30))

        assert handle_cooldown([record], 7200) is None

    def test_handle_cooldown_returns_cooldown_for_recent_fetch(self):
        record = _record(Feature.POSITION, timedelta(minutes=30))

        result = handle_cooldown([record], 7200)

        assert result.code == FetchResultCode.COOLDOWN
        assert 0 < result.details["wait"] <= 5400

    def test_split_features_ignores_fetch_from_days_ago(self):
        record = _record(Feature.POSITION, timedelta(days=21, minutes=30))

        pending, result = split_features_by_cooldown([record], [Feature.POSITION], 7200)

        assert pending == [Feature.POSITION]
        assert result is None


def _old_txs_code_requested(process_id="ref-1"):
    return EntityLoginResult(
        LoginResultCode.CODE_REQUESTED,
        message="******447",
        process_id=process_id,
        details={"pinLength": 6, "pinChannel": "SMS"},
    )


async def _prepare_old_txs_execute(uc, entity=UNICAJA, last_fetches=None):
    account_id = uuid4()
    fetcher = await _prepare_logged_in_execute(
        uc,
        entity,
        account_id,
        last_fetches=last_fetches,
        credentials={name: "value" for name in entity.credentials_template},
    )
    fetcher.transactions = AsyncMock(
        return_value=Transactions(account=[_make_account_tx(entity)], investment=[])
    )
    fetcher.request_old_txs_code = AsyncMock(return_value=None)
    uc._transaction_port.get_refs_by_entity_account = AsyncMock(return_value=set())
    return account_id, fetcher


class TestTwoFactorOldTxs:
    @pytest.mark.asyncio
    async def test_main_fetch_requests_old_txs_code_after_transactions(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.request_old_txs_code.return_value = _old_txs_code_requested()

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.CODE_REQUESTED
        assert result.details == {
            "completedFeatures": [Feature.TRANSACTIONS.value],
            "stage": FetchStage.TWO_FACTOR_OLD_TXS.value,
            "message": "******447",
            "processId": "ref-1",
            "pinLength": 6,
            "pinChannel": "SMS",
        }
        assert result.data.transactions is not None
        uc._transaction_port.save.assert_awaited_once()
        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_main_fetch_completes_when_no_older_txs_are_locked(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.request_old_txs_code.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_main_fetch_completes_with_old_txs_requirement_details(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc, CAJAMAR)
        fetcher.request_old_txs_code.return_value = EntityLoginResult(
            LoginResultCode.NOT_LOGGED,
            details={"oldTxsRequirement": "MAIN_DEVICE_SIGNATURE"},
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        assert result.details == {
            "completedFeatures": [Feature.TRANSACTIONS.value],
            "oldTxsRequirement": "MAIN_DEVICE_SIGNATURE",
        }

    @pytest.mark.asyncio
    async def test_main_fetch_reports_code_request_failure_and_completes(self):
        reporter = MagicMock()
        uc, _, _, _ = _build_use_case(error_reporter=reporter)
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.request_old_txs_code.side_effect = RuntimeError("sim boom")

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        reporter.capture_exception.assert_called_once()
        assert reporter.capture_exception.call_args.kwargs["tags"]["stage"] == (
            FetchStage.TWO_FACTOR_OLD_TXS.value
        )

    @pytest.mark.asyncio
    async def test_option_off_does_not_request_code(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.request_old_txs_code.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_option_ignored_for_unsupported_entity(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc, TRADE_REPUBLIC)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.request_old_txs_code.assert_not_awaited()
        assert not fetcher.transactions.await_args.args[1].two_factor_old_txs

    @pytest.mark.asyncio
    async def test_option_ignored_without_transactions_feature(self):
        uc, position_port, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.global_position = AsyncMock(return_value=_make_position())
        position_port.get_latest_real_position_id = AsyncMock(return_value=None)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.POSITION],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        fetcher.request_old_txs_code.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_old_stage_fetches_without_login_or_cooldown(self):
        uc, _, _, _ = _build_use_case()
        recent = FetchRecord(
            entity_id=UNICAJA.id,
            feature=Feature.TRANSACTIONS,
            date=datetime.now(tzlocal()),
        )
        account_id, fetcher = await _prepare_old_txs_execute(uc, last_fetches=[recent])
        fetcher.confirm_old_txs_code = AsyncMock(
            return_value=EntityLoginResult(LoginResultCode.CREATED)
        )
        two_factor = TwoFactor(code="282334", process_id="ref-1")

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=two_factor,
                fetch_options=FetchOptions(
                    deep=True,
                    two_factor_old_txs=True,
                    stage=FetchStage.TWO_FACTOR_OLD_TXS,
                ),
            )
        )

        assert result.code == FetchResultCode.COMPLETED
        assert result.details == {"completedFeatures": [Feature.TRANSACTIONS.value]}
        fetcher.login.assert_not_awaited()
        fetcher.confirm_old_txs_code.assert_awaited_once_with(two_factor)
        options = fetcher.transactions.await_args.args[1]
        assert options.stage == FetchStage.TWO_FACTOR_OLD_TXS
        assert not options.deep
        assert options.pointer_context is None
        uc._transaction_port.save.assert_awaited_once()
        uc._transaction_port.delete_by_entity_account_id.assert_not_awaited()
        uc._fetch_pointers_port.save.assert_not_awaited()
        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_old_stage_chains_next_code_request(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.confirm_old_txs_code = AsyncMock(
            return_value=EntityLoginResult(LoginResultCode.CREATED)
        )
        fetcher.request_old_txs_code.return_value = _old_txs_code_requested("ref-2")

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=TwoFactor(code="282334", process_id="ref-1"),
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == FetchResultCode.CODE_REQUESTED
        assert result.details["processId"] == "ref-2"
        assert result.details["stage"] == FetchStage.TWO_FACTOR_OLD_TXS.value
        assert result.confirmation_type is None

    @pytest.mark.asyncio
    async def test_main_fetch_propagates_in_app_confirmation(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc, ING)
        fetcher.request_old_txs_code.return_value = EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            confirmation_type=LoginConfirmationType.IN_APP,
            process_id="sec-1",
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(two_factor_old_txs=True),
            )
        )

        assert result.code == FetchResultCode.CODE_REQUESTED
        assert result.confirmation_type == LoginConfirmationType.IN_APP
        assert result.details["processId"] == "sec-1"
        assert result.details["stage"] == FetchStage.TWO_FACTOR_OLD_TXS.value

    @pytest.mark.asyncio
    async def test_old_stage_accepts_process_id_without_code(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc, ING)
        fetcher.confirm_old_txs_code = AsyncMock(
            return_value=EntityLoginResult(LoginResultCode.CREATED)
        )
        fetcher.request_old_txs_code.return_value = EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            confirmation_type=LoginConfirmationType.IN_APP,
            process_id="sec-2",
        )
        two_factor = TwoFactor(process_id="sec-1")

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=two_factor,
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == FetchResultCode.CODE_REQUESTED
        assert result.confirmation_type == LoginConfirmationType.IN_APP
        assert result.details["processId"] == "sec-2"
        fetcher.confirm_old_txs_code.assert_awaited_once_with(two_factor)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "login_code, expected",
        [
            (LoginResultCode.INVALID_CODE, FetchResultCode.INVALID_CODE),
            (LoginResultCode.NOT_LOGGED, FetchResultCode.NOT_LOGGED),
        ],
    )
    async def test_old_stage_maps_rejected_code(self, login_code, expected):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)
        fetcher.confirm_old_txs_code = AsyncMock(
            return_value=EntityLoginResult(login_code)
        )

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=TwoFactor(code="000000", process_id="ref-1"),
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == expected
        assert result.details["stage"] == FetchStage.TWO_FACTOR_OLD_TXS.value
        fetcher.transactions.assert_not_awaited()
        fetcher.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_old_stage_requires_code(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == FetchResultCode.INVALID_CODE
        fetcher.confirm_old_txs_code.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_old_stage_unsupported_entity(self):
        uc, _, _, _ = _build_use_case()
        account_id, fetcher = await _prepare_old_txs_execute(uc, TRADE_REPUBLIC)

        result = await uc.execute(
            FetchRequest(
                entity_account_id=account_id,
                features=[Feature.TRANSACTIONS],
                two_factor=TwoFactor(code="282334"),
                fetch_options=FetchOptions(stage=FetchStage.TWO_FACTOR_OLD_TXS),
            )
        )

        assert result.code == FetchResultCode.FEATURE_NOT_SUPPORTED
        fetcher.confirm_old_txs_code.assert_not_awaited()


class TestStockIdentities:
    WITHOUT_ISIN = StockIdentity("AAPL", "", EquityType.STOCK)
    WHOLE = StockIdentity("AAPL", "US0378331005", EquityType.STOCK)

    async def _fetch(self, uc):
        fetcher = AsyncMock(
            global_position=AsyncMock(return_value=_make_position()),
        )
        uc._position_port.get_latest_real_position_id = AsyncMock(return_value=None)
        return await uc.get_data(
            TRADE_REPUBLIC, [Feature.POSITION], fetcher, FetchOptions(), uuid4()
        )

    @pytest.mark.asyncio
    async def test_corrects_what_was_saved_without_them(self):
        uc, _, _, _ = _build_use_case()
        port = uc._stock_identity_port
        port.get_by_entity.return_value = [self.WITHOUT_ISIN, self.WHOLE]

        await self._fetch(uc)

        port.correct.assert_awaited_once_with(
            TRADE_REPUBLIC.id, [StockCorrection(self.WITHOUT_ISIN, self.WHOLE)]
        )

    @pytest.mark.asyncio
    async def test_writes_nothing_when_all_are_right(self):
        uc, _, _, _ = _build_use_case()
        uc._stock_identity_port.get_by_entity.return_value = [self.WHOLE]

        await self._fetch(uc)

        uc._stock_identity_port.correct.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_failing_to_do_it_does_not_fail_the_fetch(self):
        reporter = MagicMock()
        uc, _, _, _ = _build_use_case(error_reporter=reporter)
        uc._stock_identity_port.get_by_entity.side_effect = RuntimeError("db")

        result = await self._fetch(uc)

        assert result.code == FetchResultCode.COMPLETED
        reporter.capture_exception.assert_called_once()
