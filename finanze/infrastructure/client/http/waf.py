IMPERVA_BLOCK_MARKER = "_Incapsula_Resource"


def is_imperva_block(body: str) -> bool:
    return body.lstrip().startswith("<") and IMPERVA_BLOCK_MARKER in body
