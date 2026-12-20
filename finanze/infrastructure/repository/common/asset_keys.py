def crypto_key(contract: str, symbol: str, name: str) -> str:
    """The SQL for the key a coin is followed by, from the columns holding its
    contract, symbol and name. ``crypto_asset_key`` is the same in the domain."""
    # positions and transactions write the same coin with different letter case.
    # It means nothing in symbols and 0x addresses, but it does in the others
    return (
        f"COALESCE(CASE WHEN {contract} LIKE '0x%' THEN LOWER({contract})"
        f" ELSE NULLIF({contract}, '') END,"
        f" UPPER(NULLIF({symbol}, '')), {name})"
    )
