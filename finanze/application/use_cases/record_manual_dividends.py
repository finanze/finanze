from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_labeler import TransactionLabeler
from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.dividends import (
    DIVIDEND_PRODUCT_TYPES,
    NewManualDividend,
    RecordManualDividendsRequest,
    RecordManualDividendsResult,
    ex_date_of_ref,
)
from domain.manual_holdings import InvalidManualTrade, InvalidManualTradeReason
from domain.settlement import settlement_window
from domain.transactions import TxType
from domain.use_cases.record_manual_dividends import RecordManualDividends


class RecordManualDividendsImpl(RecordManualDividends, AtomicUCMixin):
    """Records the confirmed dividends of a hand-kept stock, ETF or fund as
    transactions, all of them or none."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        transaction_labeler: TransactionLabeler,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._ledger = holding_ledger
        self._labeler = transaction_labeler

    async def execute(
        self, request: RecordManualDividendsRequest
    ) -> RecordManualDividendsResult:
        if request.product_type not in DIVIDEND_PRODUCT_TYPES:
            raise ValueError(f"It pays no dividends: {request.product_type.value}")
        if not request.dividends:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        for dividend in request.dividends:
            self._check(dividend)
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        recorded = {
            ex_date_of_ref(tx.ref)
            for tx in await self._ledger.transactions(
                holding.entity.id, holding.product_type, holding.asset_key
            )
            if tx.type == TxType.DIVIDEND
        }
        # confirming the same ones twice records them once
        new = {
            dividend.ex_date: dividend
            for dividend in request.dividends
            if dividend.ex_date not in recorded
        }
        result = RecordManualDividendsResult()
        if not new:
            return result
        transactions = [
            self._ledger.dividend_tx(
                holding.entity, holding.product_type, holding.entry, dividend
            )
            for dividend in new.values()
        ]
        result.transactions.created.extend(
            await self._ledger.save_transactions(holding.entity.id, transactions)
        )
        await self._labeler.link_settlements(settlement_window(transactions))
        return result

    @staticmethod
    def _check(dividend: NewManualDividend):
        if (
            dividend.shares <= 0
            or dividend.amount <= 0
            or dividend.retentions < 0
            or dividend.retentions > dividend.amount
        ):
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        if not dividend.currency.strip():
            raise InvalidManualTrade(InvalidManualTradeReason.MISSING_CURRENCY)
        if dividend.date > today():
            raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today())
