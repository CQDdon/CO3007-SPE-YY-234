"""Node.js single-threaded event-loop simulator configuration."""

from typing import Optional
from .base_simulator import BaseSimulator


class NodeSimulator(BaseSimulator):
    """
    Queueing-model configuration representing Node.js:
    1 CPU worker slot (single-threaded event loop) + non-blocking I/O yield.
    """

    def __init__(
        self,
        name: Optional[str] = None,
        cpu_slots: int = 1,
        io_slots: Optional[int] = 1000,
        yield_on_io: bool = True,
        bucket_width: float = 0.01,
        warmup_time: float = 0.0,
        record_trace: bool = False,
    ) -> None:
        label = name or (f"Node.js (c={cpu_slots})" if yield_on_io else f"Blocking (c={cpu_slots})")
        super().__init__(
            name=label,
            cpu_slots=cpu_slots,
            io_slots=io_slots,
            yield_on_io=yield_on_io,
            bucket_width=bucket_width,
            warmup_time=warmup_time,
            record_trace=record_trace,
        )
