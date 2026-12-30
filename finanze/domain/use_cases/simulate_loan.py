import abc

from domain.loan_simulation import LoanSimulation, LoanSimulationParams


class SimulateLoan(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, params: LoanSimulationParams) -> LoanSimulation:
        raise NotImplementedError
