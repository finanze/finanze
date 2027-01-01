import abc

from domain.loan_simulation import LoanSimulation, LoanSimulationParams


class LoanSimulatorPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def simulate(self, params: LoanSimulationParams) -> LoanSimulation:
        raise NotImplementedError
