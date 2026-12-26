import abc

from domain.dividend_withholding import DividendWithholdingRules


class DividendWithholdingRulesPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get(self) -> DividendWithholdingRules:
        raise NotImplementedError
