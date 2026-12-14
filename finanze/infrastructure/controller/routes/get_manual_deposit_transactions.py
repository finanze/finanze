from uuid import UUID

from domain.exception.exceptions import ManualInvestmentNotFound
from domain.manual_deposit import ManualDepositTransactionsRequest
from domain.use_cases.get_manual_deposit_transactions import (
    GetManualDepositTransactions,
)
from quart import jsonify, request


async def get_manual_deposit_transactions(
    get_manual_deposit_transactions_uc: GetManualDepositTransactions, entry_id: str
):
    try:
        req = ManualDepositTransactionsRequest(
            entity_id=UUID(request.args["entity_id"]),
            entry_id=UUID(entry_id),
        )
    except (KeyError, ValueError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    try:
        transactions = await get_manual_deposit_transactions_uc.execute(req)
    except ManualInvestmentNotFound as e:
        return jsonify({"code": "NOT_FOUND", "message": str(e)}), 404

    return jsonify(
        {
            "transactions": [
                {
                    "id": str(tx.id),
                    "type": tx.type.value,
                    "date": tx.date.isoformat(),
                    "amount": tx.amount,
                    "net_amount": tx.net_amount,
                    "retentions": tx.retentions,
                    "currency": tx.currency,
                    "name": tx.name,
                }
                for tx in transactions
            ]
        }
    ), 200
