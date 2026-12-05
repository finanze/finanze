from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from dateutil.tz import tzlocal

from application.use_cases.get_benchmark_history import GetBenchmarkHistoryImpl
from domain.benchmark import (
    BenchmarkDataset,
    BenchmarkHistoryQuery,
    BenchmarkId,
    BenchmarkProxy,
    BenchmarkSeries,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import BenchmarkHistoryUnavailable

UPDATED_AT = datetime(2026, 12, 4, 5, 30, tzinfo=timezone.utc)
PROXY = BenchmarkProxy(isin="IE00B4L5Y983", name="iShares Core MSCI World")


def _dataset(last_day: date) -> BenchmarkDataset:
    days = tuple(last_day - timedelta(days=offset) for offset in (6, 5, 4, 3, 0))
    return BenchmarkDataset(
        benchmark=BenchmarkId.MSCI_WORLD,
        updated_at=UPDATED_AT,
        proxy=PROXY,
        series={
            "EUR": BenchmarkSeries(
                days=days,
                values=tuple(Dezimal(v) for v in ("10", "11", "12", "13", "14")),
                source="justetf",
            )
        },
    )


def _use_case(dataset):
    provider = AsyncMock()
    provider.get_dataset.return_value = dataset
    return GetBenchmarkHistoryImpl(provider), provider


def _today():
    return datetime.now(tzlocal()).date()


@pytest.mark.asyncio
async def test_returns_window_with_previous_close_and_metadata():
    today = _today()
    use_case, provider = _use_case(_dataset(today))

    result = await use_case.execute(
        BenchmarkHistoryQuery(
            benchmark=BenchmarkId.MSCI_WORLD,
            currency="eur",
            from_date=today - timedelta(days=4),
            to_date=today - timedelta(days=1),
        )
    )

    provider.get_dataset.assert_awaited_once_with(BenchmarkId.MSCI_WORLD)
    assert result.currency == "EUR"
    assert result.proxy == PROXY
    assert result.source == "justetf"
    assert result.updated_at == UPDATED_AT
    assert result.stale is False
    # the series' own last close, even when the window ends earlier
    assert result.last_date == today
    assert [p.date for p in result.points] == [
        today - timedelta(days=5),
        today - timedelta(days=4),
        today - timedelta(days=3),
    ]


@pytest.mark.asyncio
async def test_marks_old_data_as_stale():
    use_case, _ = _use_case(_dataset(_today() - timedelta(days=7)))

    result = await use_case.execute(
        BenchmarkHistoryQuery(benchmark=BenchmarkId.MSCI_WORLD, currency="EUR")
    )

    assert result.stale is True
    assert result.last_date == _today() - timedelta(days=7)
    assert len(result.points) == 5


@pytest.mark.asyncio
async def test_no_dataset_raises_unavailable():
    use_case, _ = _use_case(None)

    with pytest.raises(BenchmarkHistoryUnavailable):
        await use_case.execute(
            BenchmarkHistoryQuery(benchmark=BenchmarkId.SP500, currency="EUR")
        )


@pytest.mark.asyncio
async def test_missing_currency_series_raises_unavailable():
    use_case, _ = _use_case(_dataset(_today()))

    with pytest.raises(BenchmarkHistoryUnavailable):
        await use_case.execute(
            BenchmarkHistoryQuery(benchmark=BenchmarkId.MSCI_WORLD, currency="USD")
        )


@pytest.mark.asyncio
async def test_rejects_unsupported_currency_without_loading():
    use_case, provider = _use_case(_dataset(_today()))

    with pytest.raises(ValueError):
        await use_case.execute(
            BenchmarkHistoryQuery(benchmark=BenchmarkId.MSCI_WORLD, currency="GBP")
        )
    provider.get_dataset.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejects_inverted_range():
    use_case, _ = _use_case(_dataset(_today()))

    with pytest.raises(ValueError):
        await use_case.execute(
            BenchmarkHistoryQuery(
                benchmark=BenchmarkId.MSCI_WORLD,
                currency="EUR",
                from_date=date(2026, 2, 1),
                to_date=date(2026, 1, 1),
            )
        )
