import json

from finanze.app_background import MobileBackgroundApp

app = MobileBackgroundApp()


async def initialize(
    operative_system: str | None = None, os_version: str | None = None
):
    await app.initialize(operative_system=operative_system, os_version=os_version)


async def connect(username: str | None = None):
    await app.connect(username)


async def disconnect():
    await app.disconnect()


def is_connected() -> bool:
    return app.connected


async def update_quotes() -> dict:
    return await app.update_quotes()


async def update_loans() -> dict:
    return await app.update_loans()


async def update_instrument_profiles(
    force: bool = False, key: str | None = None
) -> dict:
    return await app.update_instrument_profiles(force, key)


async def get_networth_timeline(
    base_currency: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    no_calculation: bool = False,
) -> dict:
    return await app.get_networth_timeline(
        base_currency=base_currency,
        from_date=from_date,
        to_date=to_date,
        no_calculation=no_calculation,
    )


async def get_gains_timeline(query: dict | None = None) -> str:
    # as text: turning thousands of days into JS objects one by one is slower
    return json.dumps(await app.get_gains_timeline(query), separators=(",", ":"))
