import asyncio
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Generic, Optional, TypeVar

import httpx

from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore
from infrastructure.client.http.http_session import get_http_session

T = TypeVar("T")

_NOT_MODIFIED = object()


def _header(headers: dict[str, str], name: str) -> Optional[str]:
    for key, value in headers.items():
        if key.lower() == name:
            return value or None
    return None


def previous_weekday(today: date) -> date:
    """Latest weekday strictly before ``today``: the newest daily close a
    dataset published once per working day can be expected to contain."""
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


class StaticDatasetLoader(Generic[T]):
    """Loads small JSON datasets published on the static site.

    Lookup order is memory, local store and remote. A dataset is only
    re-downloaded when ``is_fresh`` says it is outdated, at most once per
    cooldown, and the last good copy keeps being served when the remote is
    unreachable or publishes something invalid. A key the remote does not
    publish (404) is retried less often. Re-downloads are conditional on the
    ETag of the copy in memory, so an unchanged dataset costs a 304.
    """

    TIMEOUT = 15
    REFRESH_COOLDOWN = timedelta(hours=1)
    NOT_PUBLISHED_COOLDOWN = timedelta(hours=24)

    def __init__(
        self,
        name: str,
        base_url: str,
        parse: Callable[[str, Any], Optional[T]],
        is_fresh: Callable[[T], bool],
        store: Optional[StaticDatasetStore] = None,
    ):
        self._name = name
        self._base_url = base_url.rstrip("/")
        self._parse = parse
        self._is_fresh = is_fresh
        self._store = store
        self._log = logging.getLogger(__name__)
        self._session = get_http_session()
        self._datasets: dict[str, T] = {}
        self._last_attempt: dict[str, datetime] = {}
        self._cooldowns: dict[str, timedelta] = {}
        self._etags: dict[str, str] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def load(self, key: str) -> Optional[T]:
        cached = self._datasets.get(key)
        if cached is not None and self._is_fresh(cached):
            return cached

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            latest = self._datasets.get(key)
            if latest is None:
                latest = await self._load_from_store(key)
                if latest is not None:
                    self._datasets[key] = latest
            if latest is not None and self._is_fresh(latest):
                return latest
            return await self._refresh(key, latest)

    async def _refresh(self, key: str, latest: Optional[T]) -> Optional[T]:
        if not self._cooldown_elapsed(key):
            return latest

        self._last_attempt[key] = datetime.now(timezone.utc)
        self._cooldowns.pop(key, None)
        etag = self._etags.get(key) if latest is not None else None
        fetched = await self._fetch_remote(key, etag)
        if fetched is None or fetched is _NOT_MODIFIED:
            return latest

        raw, new_etag = fetched
        dataset = self._safe_parse(key, raw)
        if dataset is None:
            return latest

        self._datasets[key] = dataset
        if new_etag:
            self._etags[key] = new_etag
        else:
            self._etags.pop(key, None)
        await self._persist(key, raw)
        return dataset

    def _cooldown_elapsed(self, key: str) -> bool:
        last = self._last_attempt.get(key)
        if last is None:
            return True
        cooldown = self._cooldowns.get(key, self.REFRESH_COOLDOWN)
        return datetime.now(timezone.utc) - last >= cooldown

    async def _fetch_remote(self, key: str, etag: Optional[str] = None) -> Any:
        """Returns ``(raw, etag)``, ``_NOT_MODIFIED`` or None on failure."""
        url = f"{self._base_url}/{key}.json"
        kwargs = {"headers": {"If-None-Match": etag}} if etag else {}
        try:
            response = await self._session.get(url, timeout=self.TIMEOUT, **kwargs)
            if response.status == 304 and etag:
                return _NOT_MODIFIED
            if response.status == 404:
                self._cooldowns[key] = self.NOT_PUBLISHED_COOLDOWN
                self._log.warning(f"{self._name} dataset {key} is not published")
                return None
            if not response.ok:
                body = await response.text()
                self._log.error(
                    f"Error fetching {self._name} dataset {key}: "
                    f"{response.status} {body[:200]}"
                )
                return None
            raw = await response.json()
            return raw, _header(response.headers, "etag")
        except (httpx.RequestError, TimeoutError) as e:
            self._log.error(f"Failed fetching {self._name} dataset {key}: {e}")
            return None
        except ValueError as e:
            self._log.error(f"Failed decoding {self._name} dataset {key}: {e}")
            return None

    def _safe_parse(self, key: str, raw: Any) -> Optional[T]:
        try:
            dataset = self._parse(key, raw)
        except Exception as e:
            self._log.error(f"Invalid {self._name} dataset {key}: {e}")
            return None
        if dataset is None:
            self._log.error(f"Invalid {self._name} dataset {key}")
        return dataset

    async def _persist(self, key: str, raw: Any) -> None:
        if self._store is None:
            return
        try:
            await self._store.save(key, json.dumps(raw, separators=(",", ":")))
        except Exception as e:
            self._log.warning(f"Failed to persist {self._name} dataset {key}: {e}")

    async def _load_from_store(self, key: str) -> Optional[T]:
        if self._store is None:
            return None
        try:
            raw_text = await self._store.load(key)
        except Exception as e:
            self._log.warning(
                f"Failed to load {self._name} dataset {key} from store: {e}"
            )
            return None
        if not raw_text:
            return None
        try:
            raw = json.loads(raw_text)
        except ValueError as e:
            self._log.warning(f"Corrupt stored {self._name} dataset {key}: {e}")
            return None
        return self._safe_parse(key, raw)
