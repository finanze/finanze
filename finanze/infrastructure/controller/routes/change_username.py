from quart import jsonify, request

from domain.exception.exceptions import (
    FeatureNotSupported,
    InvalidUsername,
    UserAlreadyExists,
    UserNotFound,
)
from domain.use_cases.change_username import ChangeUsername


async def change_username(change_username_uc: ChangeUsername):
    body = await request.get_json()
    username = body.get("username")
    if not username:
        return jsonify({"message": "Username not provided"}), 400

    try:
        await change_username_uc.execute(username)
        return "", 204

    except FeatureNotSupported as e:
        return jsonify({"message": str(e)}), 403

    except InvalidUsername:
        return jsonify({"message": "Invalid username"}), 400

    except UserNotFound:
        return jsonify({"message": "Username not found"}), 404

    except UserAlreadyExists as e:
        return jsonify({"message": str(e)}), 409
