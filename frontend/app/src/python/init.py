from finanze.app import MobileApp
from finanze.logs import configure_logging

app = MobileApp()


async def initialize(
    operative_system: str | None = None, os_version: str | None = None
):
    configure_logging()
    await app.initialize(operative_system=operative_system, os_version=os_version)


async def initialize_deferred():
    await app.initialize_deferred()


async def wait_feature_flags():
    await app.ff_client.wait_known()


async def wait_fresh_feature_flags():
    await app.ff_client.wait_loaded()


async def initialize_lazy():
    await app.initialize_lazy()
