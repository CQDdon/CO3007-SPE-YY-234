"""Bun multi-worker / threadpool simulator configuration."""

from typing import Optional
from .base_simulator import BaseSimulator


class BunSimulator(BaseSimulator):
    """
    Queueing-model configuration representing Bun multi-worker / runtime pool.
    Defaults to c=4 CPU worker slots and non-blocking async I/O (yield_on_io=True).
    Note: Can be configured with cpu_slots=1 for single-core fairness parity
    or yield_on_io=False for synchronous blocking sensitivity baselines.
    """

    def __init__(
        self,
        name: Optional[str] = None,
        cpu_slots: int = 4,
        io_slots: Optional[int] = 1000,
        yield_on_io: bool = True,
        bucket_width: float = 0.01,
        warmup_time: float = 0.0,
        record_trace: bool = False,
    ) -> None:
        label = name or (f"Bun (c={cpu_slots})" if yield_on_io else f"Bun-Blocking (c={cpu_slots})")
        super().__init__(
            name=label,
            cpu_slots=cpu_slots,
            io_slots=io_slots,
            yield_on_io=yield_on_io,
            bucket_width=bucket_width,
            warmup_time=warmup_time,
            record_trace=record_trace,
        )
