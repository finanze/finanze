from uuid import UUID

from quart import jsonify, request

from domain.exception.exceptions import (
    MissingFieldsError,
    RelatedAccountNotFound,
    RelatedFundPortfolioNotFound,
    EntityNameAlreadyExists,
    EntityNotFound,
)
from domain.global_position import UpdatePositionRequest, CryptoEntityDetails
from domain.manual_holdings import InvalidManualTrade
from domain.use_cases.update_position import UpdatePosition
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_entry_options,
    map_manual_products,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)
from infrastructure.controller.routes.manual_holding_errors import (
    invalid_manual_trade_response,
)


async def update_position(update_position_uc: UpdatePosition):
    body = await request.get_json()
    if not isinstance(body, dict):
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "Expected a JSON object"}
        ), 400

    try:
        raw_products = body.get("products", {})
        products = map_manual_products(raw_products)
        entry_options = map_manual_entry_options(raw_products)
        entity_id = None
        entity_id_raw = body.get("entity_id")
        if entity_id_raw:
            entity_id = UUID(entity_id_raw)
        new_entity_name = body.get("new_entity_name")
        if not entity_id and not new_entity_name:
            raise MissingFieldsError(["entity_id", "new_entity_name"])
        new_entity_icon_url = body.get("new_entity_icon_url")
        raw_net_crypto_entity_details = body.get("net_crypto_entity_details")
        discard_transactions_of = [
            UUID(str(entry_id))
            for entry_id in body.get("discard_transactions_of") or []
        ]
        entries_added_by_mistake = [
            UUID(str(entry_id))
            for entry_id in body.get("entries_added_by_mistake") or []
        ]
        net_crypto_entity_details = None
        if raw_net_crypto_entity_details:
            net_crypto_entity_details = CryptoEntityDetails(
                provider=raw_net_crypto_entity_details["provider"],
                provider_asset_id=raw_net_crypto_entity_details["provider_asset_id"],
            )
    except MissingFieldsError as mfe:
        return jsonify({"code": "MISSING_FIELDS", "missing": mfe.missing_fields}), 400
    except (ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    req = UpdatePositionRequest(
        entity_id=entity_id,
        new_entity_name=new_entity_name,
        products=products,
        new_entity_icon_url=new_entity_icon_url,
        net_crypto_entity_details=net_crypto_entity_details,
        create_investment_txs=bool(body.get("create_investment_txs", True)),
        discard_transactions_of=discard_transactions_of,
        entries_added_by_mistake=entries_added_by_mistake,
        entry_options=entry_options,
    )
    try:
        result = await update_position_uc.execute(req)
    except EntityNameAlreadyExists as e:
        return jsonify({"code": "CONFLICT", "message": str(e)}), 409
    except EntityNotFound:
        return jsonify({"code": "NOT_FOUND", "message": "Entity not found"}), 404
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    except (RelatedAccountNotFound, RelatedFundPortfolioNotFound) as e:
        return (
            jsonify({"code": "INVALID_REQUEST", "message": str(e)}),
            400,
        )

    return jsonify(
        {
            "entity_id": str(result.entity_id),
            "transactions": map_manual_transaction_changes(result.transactions),
        }
    ), 200
