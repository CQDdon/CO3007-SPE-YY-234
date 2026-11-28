"""Explicit Bun Workers fed by a shared application-level dispatcher."""

from typing import Optional
from .base_simulator import BaseSimulator
from ..models.request import Request, RequestState


class BunSimulator(BaseSimulator):
    """
    A central application dispatcher sends each ready CPU phase to any free
    Worker. While I/O is pending, that Worker can handle other messages; the
    I/O continuation is sent through the dispatcher again. This is a possible
    Bun Worker application design, not automatic Bun routing. Message and
    serialization costs are modeled as zero until measured.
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

    async def _dispatch_cpu_phase(
        self, req: Request, duration: float, waiting_state: RequestState,
        exec_state: RequestState, ts_key: str,
    ) -> None:
        """Send a ready CPU phase to the shared Worker-dispatch queue."""
        await self._run_cpu_burst(req, duration, waiting_state, exec_state, ts_key)

    async def _run_request_phases(self, req: Request) -> None:
        """Return post-I/O work to the dispatcher instead of pinning a Worker."""
        if not self.yield_on_io:
            await super()._run_request_phases(req)
            return
        if req.cpu_pre > 0.0:
            await self._dispatch_cpu_phase(
                req, req.cpu_pre, RequestState.WAITING_CPU_PRE,
                RequestState.EXECUTING_CPU_PRE, "cpu_pre"
            )
        if req.io_delay > 0.0:
            await self._run_io_phase(req)
        if req.cpu_post > 0.0:
            await self._dispatch_cpu_phase(
                req, req.cpu_post, RequestState.WAITING_CPU_POST,
                RequestState.EXECUTING_CPU_POST, "cpu_post"
            )
