import asyncio
import logging
from typing import TYPE_CHECKING

from infrastructure.controller.router import Router
from infrastructure.repository.db.capacitor_client import CapacitorDBClient
from infrastructure.repository.db.capacitor_db_manager import CapacitorDBManager
from infrastructure.user_files.capacitor_data_manager import (
    CapacitorSingleUserDataManager,
)
from infrastructure.config.capacitor_server_details_adapter import (
    CapacitorServerDetailsAdapter,
)
from infrastructure.client.features.capacitor_feature_flag_client import (
    CapacitorFeatureFlagClient,
)
from infrastructure.telemetry.bridge_error_reporter import (
    BridgeErrorReporter,
    get_environment,
)
from infrastructure.telemetry.capacitor_telemetry_consent import (
    CapacitorTelemetryConsent,
)

from finanze.build_config import INCLUDE_CONNECTIONS

from domain.platform import OS, Distribution, parse_os
from domain.telemetry import TelemetryContext

from application.use_cases.get_status import GetStatusImpl
from application.use_cases.get_telemetry_consent import GetTelemetryConsentImpl
from application.use_cases.update_telemetry_consent import UpdateTelemetryConsentImpl

if TYPE_CHECKING:
    from finanze.app_deferred import DeferredComponents
    from finanze.app_lazy import LazyComponents


class MobileAppCore:
    def __init__(self):
        self.log = logging.getLogger(__name__)
        self._router = Router()
        self.operative_system: OS | None = None
        self.os_version: str | None = None
        self._deferred: "DeferredComponents | None" = None
        self._deferred_ready = asyncio.Event()
        self._deferred_loading = False
        self._lazy: "LazyComponents | None" = None
        self._lazy_ready = asyncio.Event()
        self._lazy_loading = False

        self.db_client: CapacitorDBClient | None = None
        self.db_manager: CapacitorDBManager | None = None
        self.data_manager: CapacitorSingleUserDataManager | None = None

        self.status: GetStatusImpl | None = None
        self.ff_client: CapacitorFeatureFlagClient | None = None
        self.error_reporter: BridgeErrorReporter | None = None
        self.get_telemetry_consent: GetTelemetryConsentImpl | None = None
        self.update_telemetry_consent: UpdateTelemetryConsentImpl | None = None

    @property
    def router(self):
        return self._router

    @property
    def deferred(self) -> "DeferredComponents | None":
        return self._deferred

    @property
    def lazy(self) -> "LazyComponents | None":
        return self._lazy

    def is_deferred_ready(self) -> bool:
        return self._deferred_ready.is_set()

    def is_lazy_ready(self) -> bool:
        return self._lazy_ready.is_set()

    async def wait_deferred(self) -> "DeferredComponents":
        await self._deferred_ready.wait()
        return self._deferred

    async def wait_lazy(self) -> "LazyComponents":
        await self._lazy_ready.wait()
        return self._lazy

    async def initialize(
        self, operative_system: str | None = None, os_version: str | None = None
    ):
        self.operative_system = parse_os(operative_system)
        self.os_version = os_version

        self.db_client = CapacitorDBClient()
        self.db_manager = CapacitorDBManager(self.db_client)
        self.data_manager = CapacitorSingleUserDataManager()

        users = await self.data_manager.get_users()

        server_details = CapacitorServerDetailsAdapter(
            self.operative_system, self.os_version
        )
        self.ff_client = CapacitorFeatureFlagClient(
            users=users, operative_system=server_details.get_os()
        )
        if not INCLUDE_CONNECTIONS:
            self.ff_client.fix("CONNECTIONS", "OFF")
        await self.ff_client.restore()
        self.status = GetStatusImpl(
            self.db_manager,
            self.data_manager,
            server_details,
            self.ff_client,
        )

        await self._setup_telemetry(server_details)

        self._setup_core_routes()

        print("MobileApp Core Initialized")

    def _setup_core_routes(self):
        from finanze.mobile_routes import setup_core_routes

        setup_core_routes(self.router, self)

    async def _setup_telemetry(self, server_details):
        consent_port = CapacitorTelemetryConsent()
        self.error_reporter = BridgeErrorReporter()
        self.get_telemetry_consent = GetTelemetryConsentImpl(consent_port)
        self.update_telemetry_consent = UpdateTelemetryConsentImpl(
            consent_port, self.error_reporter
        )
        self._router.error_reporter = self.error_reporter

        try:
            consent = await self.get_telemetry_consent.execute()
        except Exception:
            self.log.warning("Could not read telemetry consent", exc_info=True)
            return

        details = await server_details.get_backend_details()
        self.error_reporter.set_context(
            TelemetryContext(
                environment=get_environment(),
                release=details.version,
                operative_system=self.operative_system,
                os_version=self.os_version,
                distribution=Distribution.MOBILE,
                install_id=consent.install_id,
            )
        )
        self.error_reporter.set_enabled(consent.error_reporting)

    async def initialize_deferred(self):
        if self._deferred_ready.is_set():
            return
        if self._deferred_loading:
            await self._deferred_ready.wait()
            return

        self._deferred_loading = True
        try:
            from finanze.app_deferred import DeferredComponents

            self._deferred = DeferredComponents(self)
            await self._deferred.initialize()
            self._setup_deferred_routes()

            # Never awaited here: the user's data is on the device, so the login
            # must work the same with a slow connection or without one
            self.ff_client.start_loading()
            self._deferred.start_loading_remote_data()

            self._deferred_ready.set()
            print("MobileApp Deferred Components Initialized")
        finally:
            self._deferred_loading = False

    def _setup_deferred_routes(self):
        from finanze.mobile_routes import setup_deferred_routes

        setup_deferred_routes(self.router, self._deferred)

    async def initialize_lazy(self):
        if self._lazy_ready.is_set():
            return
        if self._lazy_loading:
            await self._lazy_ready.wait()
            return

        self._lazy_loading = True
        try:
            if INCLUDE_CONNECTIONS:
                from infrastructure.client.entity.financial.tr.tr_websocket_patch import (
                    apply_traderepublic_websocket_patch,
                )

                apply_traderepublic_websocket_patch()

            from finanze.app_lazy import LazyComponents

            self._lazy = LazyComponents(self, self._deferred)
            await self._lazy.initialize()
            self._setup_lazy_routes()

            self._lazy_ready.set()
            print("MobileApp Lazy Components Initialized")
        finally:
            self._lazy_loading = False

    def _setup_lazy_routes(self):
        from finanze.mobile_routes import setup_lazy_routes

        setup_lazy_routes(self.router, self._lazy)
