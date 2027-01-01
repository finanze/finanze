import json
from typing import Optional

from domain.dezimal import Dezimal
from domain.global_position import AlternativeInfo, AlternativeInterestPayment

_DECIMAL_FIELDS = ("shares", "entry_company_value", "company_value")
_FLAG_FIELDS = ("tax_relief", "variable_interest")


def dump_alternative_info(info: Optional[AlternativeInfo]) -> Optional[str]:
    if info is None:
        return None
    data = {}
    for name in _DECIMAL_FIELDS:
        value = getattr(info, name)
        if value is not None:
            data[name] = str(value)
    for name in _FLAG_FIELDS:
        if getattr(info, name):
            data[name] = True
    if info.interest_payment:
        data["interest_payment"] = info.interest_payment.value
    return json.dumps(data) if data else None


def load_alternative_info(raw: Optional[str]) -> Optional[AlternativeInfo]:
    if not raw:
        return None
    data = json.loads(raw)
    return AlternativeInfo(
        **{
            name: Dezimal(data[name])
            for name in _DECIMAL_FIELDS
            if data.get(name) is not None
        },
        **{name: bool(data.get(name)) for name in _FLAG_FIELDS},
        interest_payment=AlternativeInterestPayment(data["interest_payment"])
        if data.get("interest_payment")
        else None,
    )
