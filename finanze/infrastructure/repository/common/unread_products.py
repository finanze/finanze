import json
from collections.abc import Sequence

from domain.global_position import UnreadProduct

EXCEPT_UNREAD = (
    " AND NOT (product_type IS ? AND name NOT IN (SELECT value FROM json_each(?)))"
)


def except_unread(unread: Sequence[UnreadProduct]) -> tuple[str, list[str]]:
    """The condition, with its parameters, that leaves out of a deletion the
    investments which could not be read."""
    params = []
    for product in unread:
        params += [product.product_type.value, json.dumps(sorted(product.read))]
    return EXCEPT_UNREAD * len(unread), params
