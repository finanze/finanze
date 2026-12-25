import asyncio
import json
from typing import Any, Optional

import js

from domain.status import FeatureFlags, FFValue
from infrastructure.client.features.feature_flag_client import FeatureFlagClient


class CapacitorFeatureFlagClient(FeatureFlagClient):
    """Keeps the last flags received on the device, so the app can start with
    them while the fresh ones load, or without a connection."""

    KEY = "feature_flags"
    LOAD_TIMEOUT = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._fixed: FeatureFlags = {}
        self._received: Optional[dict[str, Any]] = None
        self._restored = False
        self._load_task: Optional[asyncio.Task] = None

    def fix(self, ff_name: str, value: FFValue):
        self._fixed[ff_name] = value

    async def restore(self):
        try:
            raw = await js.jsBridge.preferences.get(self.KEY)
            if not raw:
                return
            self._features = super()._evaluate_features(json.loads(raw))
            self._restored = True
        except Exception as e:
            self._log.warning(f"Failed to restore the saved feature flags: {e!r}")

    def start_loading(self):
        self._load_task = asyncio.create_task(self.load())

    async def load(self):
        self._received = None
        try:
            async with asyncio.timeout(self.LOAD_TIMEOUT):
                await super().load()
        except TimeoutError:
            self._log.warning("Feature flags took too long to load")
        await self._save()

    async def wait_known(self):
        if not self._restored:
            await self.wait_loaded()

    async def wait_loaded(self):
        if self._load_task:
            await asyncio.wait({self._load_task})

    def _evaluate_features(self, data: dict[str, Any]) -> FeatureFlags:
        # An error page or a captive portal must not wipe the flags in use
        if not isinstance(data, dict) or not isinstance(data.get("features"), dict):
            self._log.warning("Unexpected feature flags response, keeping the current")
            return self._features
        features = super()._evaluate_features(data)
        self._received = data
        return features

    async def _save(self):
        if self._received is None:
            return
        try:
            await js.jsBridge.preferences.set(self.KEY, json.dumps(self._received))
        except Exception as e:
            self._log.warning(f"Failed to save the feature flags: {e!r}")

    def get_all(self) -> FeatureFlags:
        return {**super().get_all(), **self._fixed}

    def get_value(self, ff_name: str) -> Optional[FFValue]:
        return self._fixed.get(ff_name, super().get_value(ff_name))
