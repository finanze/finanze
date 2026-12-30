from application.ports.loan_simulator_port import LoanSimulatorPort
from domain.loan_simulation import LoanSimulation, LoanSimulationParams
from domain.use_cases.simulate_loan import SimulateLoan


class SimulateLoanImpl(SimulateLoan):
    def __init__(self, loan_simulator: LoanSimulatorPort):
        self._loan_simulator = loan_simulator

    async def execute(self, params: LoanSimulationParams) -> LoanSimulation:
        return self._loan_simulator.simulate(params)
