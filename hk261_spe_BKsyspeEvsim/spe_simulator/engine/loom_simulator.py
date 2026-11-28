"""Java Spring Boot + Virtual Threads (Project Loom) simulator configuration."""

from typing import Optional
from .base_simulator import BaseSimulator


class LoomSimulator(BaseSimulator):
    """
    Queueing-model configuration representing Java Spring Boot with Virtual Threads
    (Project Loom): configurable carrier CPU pool (c=4 or c=8) with automatic
    unmounting on blocking I/O (yield_on_io=True), vs platform-thread pinning/blocking
    baseline (yield_on_io=False).
    """

    def __init__(
        self,
        name: Optional[str] = None,
        cpu_slots: int = 8,
        io_slots: Optional[int] = 1000,
        yield_on_io: bool = True,
        bucket_width: float = 0.01,
        warmup_time: float = 0.0,
        record_trace: bool = False,
    ) -> None:
        label = name or (
            f"Java Loom (c={cpu_slots})" if yield_on_io else f"Platform Threads (c={cpu_slots})"
        )
        super().__init__(
            name=label,
            cpu_slots=cpu_slots,
            io_slots=io_slots,
            yield_on_io=yield_on_io,
            bucket_width=bucket_width,
            warmup_time=warmup_time,
            record_trace=record_trace,
        )
