from domain.dezimal import Dezimal
from domain.instrument_exposure import ExposureDimension, ManualExposureRequest


def map_manual_exposure(body: dict) -> ManualExposureRequest:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")
    key = body.get("key")
    if not isinstance(key, str) or not key.strip():
        raise ValueError("key must be a string")
    weights = body.get("weights")
    if weights is not None:
        if not isinstance(weights, dict):
            raise ValueError("weights must be a JSON object")
        weights = {code: Dezimal(str(weight)) for code, weight in weights.items()}
    return ManualExposureRequest(
        key=key.strip().upper(),
        dimension=ExposureDimension(body.get("dimension")),
        weights=weights,
    )
