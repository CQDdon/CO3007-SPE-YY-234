"""Loom virtual-thread lifecycle with pooled carrier slots."""

from typing import Optional
from .base_simulator import BaseSimulator
from ..models.request import Request, RequestState


class LoomSimulator(BaseSimulator):
    """
    Each request represents a virtual thread. CPU phases enter one shared
    ready FIFO and may use any carrier. I/O unmounts it from the carrier;
    completion returns it to the ready FIFO. The real JDK scheduler uses
    work stealing rather than one global FIFO, and this Python model creates
    no actual Java virtual threads.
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

    async def _run_request_phases(self, req: Request) -> None:
        """Unmount at I/O and resume on any available carrier slot."""
        if not self.yield_on_io:
            await super()._run_request_phases(req)
            return
        if req.cpu_pre > 0.0:
            await self._run_cpu_burst(
                req, req.cpu_pre, RequestState.WAITING_CPU_PRE,
                RequestState.EXECUTING_CPU_PRE, "cpu_pre"
            )
        if req.io_delay > 0.0:
            await self._run_io_phase(req)
        if req.cpu_post > 0.0:
            await self._run_cpu_burst(
                req, req.cpu_post, RequestState.WAITING_CPU_POST,
                RequestState.EXECUTING_CPU_POST, "cpu_post"
            )
