from .base_simulator import BaseSimulator


class LoomSimulator(BaseSimulator):
    """
    Java Spring Boot Project Loom Simulation Model.
    Carrier thread pool (ForkJoinPool) executing lightweight virtual threads.
    Configurable carrier threads (c = 4 or c = 8).
    Virtual threads unmount on I/O wait and remount onto available carrier threads upon completion.
    """
    def __init__(self, cpu_slots: int = 4, bucket_width: float = 0.01):
        super().__init__(name=f"Java Loom (c={cpu_slots})", cpu_slots=cpu_slots, io_slots=1000, bucket_width=bucket_width)
