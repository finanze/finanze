from datetime import timedelta

from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.goal_port import GoalPort
from application.ports.transaction_port import TransactionPort
from domain.cashflow import rate_converter
from domain.goal import Goal, GoalMetric, contributed_amount
from domain.use_cases.get_goals import GetGoals


class GetGoalsImpl(GetGoals):
    def __init__(
        self,
        goal_port: GoalPort,
        transaction_port: TransactionPort,
        entity_port: EntityPort,
        exchange_rate_storage: ExchangeRateStorage,
    ):
        self._goal_port = goal_port
        self._transaction_port = transaction_port
        self._entity_port = entity_port
        self._exchange_rate_storage = exchange_rate_storage

    async def execute(self) -> list[Goal]:
        goals = await self._goal_port.get_all()
        tracked = [
            goal
            for goal in goals
            if goal.metric == GoalMetric.CONTRIBUTED and goal.start_date is not None
        ]
        if not tracked:
            return goals

        disabled = [e.id for e in await self._entity_port.get_disabled_entities()]
        txs = await self._transaction_port.get_all(
            excluded_entities=disabled,
            # Transactions stored in another offset can fall on the eve of the local day
            from_date=min(goal.start_date for goal in tracked) - timedelta(days=1),
            product_types=sorted(
                {goal.product_type for goal in tracked}, key=lambda t: t.value
            ),
        )
        rates = await self._exchange_rate_storage.get()
        for goal in tracked:
            goal.contributed = contributed_amount(
                goal, txs.investment or [], rate_converter(rates, goal.currency)
            )
        return goals
