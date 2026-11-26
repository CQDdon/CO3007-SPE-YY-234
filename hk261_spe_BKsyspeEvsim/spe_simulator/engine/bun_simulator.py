from .base_simulator import BaseSimulator


class BunSimulator(BaseSimulator):
    """
    Bun Simulation Model.
    Multi-threaded JavaScriptCore runtime with worker pool (default c = 4 CPU slots).
    """
    def __init__(self, cpu_slots: int = 4, bucket_width: float = 0.01):
        super().__init__(name="Bun", cpu_slots=cpu_slots, io_slots=1000, bucket_width=bucket_width)
