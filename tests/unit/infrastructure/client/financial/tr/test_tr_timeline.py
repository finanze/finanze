import asyncio
from unittest.mock import AsyncMock

import pytest

from infrastructure.client.entity.financial.tr.tr_timeline import TRTimeline


class TestTRTimelineTimeout:
    @pytest.mark.asyncio
    async def test_fetch_returns_collected_events_on_recv_timeout(self):
        tr = AsyncMock()
        tr.timeline_transactions = AsyncMock()
        tr.recv = AsyncMock(side_effect=asyncio.TimeoutError())

        timeline = TRTimeline(
            tr, requested_data=["timelineTransactions", "timelineDetailV2"]
        )
        timeline.events = [{"id": "kept"}]
        timeline.FETCH_TIMEOUT = 0.01

        result = await timeline.fetch()

        assert result == [{"id": "kept"}]
        tr.timeline_transactions.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_a_list_cut_short_is_an_error(self):
        tr = AsyncMock()
        tr.recv = AsyncMock(side_effect=asyncio.TimeoutError())
        timeline = TRTimeline(tr, requested_data=["timelineTransactions"])

        with pytest.raises(asyncio.TimeoutError):
            await timeline.fetch()


class TestTRTimelineWithoutDetails:
    @pytest.mark.asyncio
    async def test_returns_timeline_events_without_requesting_details(self):
        tr = AsyncMock()
        tr.timeline_transactions = AsyncMock()
        tr.timeline_detail_v2 = AsyncMock()
        events = [
            {
                "id": "e1",
                "timestamp": "2026-09-20T10:00:00.000+0000",
                "action": {"type": "timelineDetail", "payload": "e1"},
            },
            {
                "id": "e2",
                "timestamp": "2026-09-19T10:00:00.000+0000",
                "action": {"type": "timelineDetail", "payload": "e2"},
            },
        ]
        tr.recv = AsyncMock(
            return_value=(
                None,
                {"type": "timelineTransactions"},
                {"items": events, "cursors": {}},
            )
        )

        timeline = TRTimeline(tr, requested_data=["timelineTransactions"])
        result = await timeline.fetch()

        assert [event["id"] for event in result] == ["e1", "e2"]
        tr.timeline_detail_v2.assert_not_awaited()


class TestTRTimelineRegisteredEvents:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "stop_at_registered, expected", [(True, ["new"]), (False, ["new", "missed"])]
    )
    async def test_registered_events_stop_the_reading_or_are_skipped(
        self, stop_at_registered, expected
    ):
        tr = AsyncMock()
        tr.recv = AsyncMock(
            return_value=(
                None,
                {"type": "timelineTransactions"},
                {
                    "items": [
                        {
                            "id": event_id,
                            "timestamp": f"2026-09-{day}T10:00:00.000+0000",
                        }
                        for event_id, day in [
                            ("new", 20),
                            ("known", 19),
                            ("missed", 18),
                        ]
                    ],
                    "cursors": {},
                },
            )
        )

        timeline = TRTimeline(
            tr,
            requested_data=["timelineTransactions"],
            already_registered_ids={"known"},
            stop_at_registered=stop_at_registered,
        )

        assert [event["id"] for event in await timeline.fetch()] == expected
