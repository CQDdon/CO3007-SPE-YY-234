"""Bun parallel multi-worker event-loop simulator (c independent M/M/1 queues)."""

from __future__ import annotations

import asyncio
from collections import deque
import random
from typing import Deque, Dict, List, Optional, Tuple

from .base_simulator import BaseSimulator
from ..models.event_types import SimEventType
from ..models.request import Request, RequestState


class BunSimulator(BaseSimulator):
    """
    Queueing-model configuration representing Bun with ``c=4`` parallel isolated
    worker event loops (``4 x M/M/1`` queues running concurrently, NO shared FIFO
    work stealing across workers).

    On arrival, each request is routed to one worker ``w in [0, c-1]`` and runs
    its ``cpu_pre``, async I/O yield (if ``yield_on_io=True``), and ``cpu_post``
    callback on that worker's private FIFO queue. With uniform random routing on
    Poisson(lambda) arrivals, each worker forms an independent M/M/1 queue with
    effective arrival rate ``lambda / c``.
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
        routing_policy: str = "random",
        routing_seed: int = 42,
    ) -> None:
        if routing_policy not in ("random", "round_robin"):
            raise ValueError(f"Unsupported routing_policy: {routing_policy}")
        label = name or (
            f"Bun (c={cpu_slots}, {cpu_slots}xM/M/1)"
            if (cpu_slots > 1 and yield_on_io)
            else (f"Bun (c={cpu_slots})" if yield_on_io else f"Bun-Blocking (c={cpu_slots})")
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
        self.routing_policy = routing_policy
        self.routing_seed = routing_seed
        self._routing_rng = random.Random(routing_seed)
        self._rr_cursor = 0
        self.worker_queues: List[Deque[Tuple[Request, asyncio.Future]]] = [
            deque() for _ in range(cpu_slots)
        ]
        self.worker_busy: List[Optional[Request]] = [None] * cpu_slots
        self.request_worker: Dict[int, int] = {}

    def _current_cpu_queue_len(self) -> int:
        """Total requests queued across all c independent worker FIFO queues."""
        return sum(len(q) for q in self.worker_queues)

    def _assign_worker(self, req: Request) -> int:
        if req.id in self.request_worker:
            return self.request_worker[req.id]
        if self.cpu_slots == 1:
            w = 0
        elif self.routing_policy == "round_robin":
            w = self._rr_cursor % self.cpu_slots
            self._rr_cursor += 1
        else:
            # Independent uniform 1/c dispatch splits Poisson(lambda) into c independent M/M/1 streams
            w = self._routing_rng.randrange(self.cpu_slots)
        self.request_worker[req.id] = w
        return w

    async def _acquire_worker(
        self, req: Request, worker_id: int, waiting_state: RequestState
    ) -> None:
        if self.worker_busy[worker_id] is None:
            self.worker_busy[worker_id] = req
            self.active_cpu_requests[req.id] = req
            self._record_event(SimEventType.CPU_START, req.id)
            return

        req.state = waiting_state
        wait_start = self.current_time
        assert self._loop is not None
        fut = self._loop.create_future()
        self.worker_queues[worker_id].append((req, fut))
        self._ready_count -= 1
        try:
            woke_at = await fut
        except asyncio.CancelledError:
            self._ready_count += 1
            raise
        req.wait_cpu += max(0.0, woke_at - wait_start)
        self._record_event(SimEventType.CPU_START, req.id)

    def _release_worker(self, req: Request, worker_id: int) -> None:
        if self._shutting_down:
            return
        self.active_cpu_requests.pop(req.id, None)
        q = self.worker_queues[worker_id]
        if q:
            next_req, next_fut = q.popleft()
            self.worker_busy[worker_id] = next_req
            self.active_cpu_requests[next_req.id] = next_req
            if not next_fut.done():
                self._ready_count += 1
                next_fut.set_result(self.current_time)
        else:
            self.worker_busy[worker_id] = None

    async def _dispatch_cpu_phase(
        self,
        req: Request,
        worker_id: int,
        duration: float,
        waiting_state: RequestState,
        exec_state: RequestState,
        ts_key: str,
    ) -> None:
        """Execute a CPU phase strictly on the request's assigned worker queue."""
        await self._acquire_worker(req, worker_id, waiting_state)
        try:
            await self._run_cpu_phase(req, duration, exec_state, ts_key)
        finally:
            self._release_worker(req, worker_id)

    async def _run_request_phases(self, req: Request) -> None:
        """Execute request on its assigned M/M/1 worker event loop."""
        worker_id = self._assign_worker(req)
        if self.yield_on_io:
            if req.cpu_pre > 0.0:
                await self._dispatch_cpu_phase(
                    req, worker_id, req.cpu_pre,
                    RequestState.WAITING_CPU_PRE, RequestState.EXECUTING_CPU_PRE, "cpu_pre",
                )
            if req.io_delay > 0.0:
                await self._run_io_phase(req)
            if req.cpu_post > 0.0:
                await self._dispatch_cpu_phase(
                    req, worker_id, req.cpu_post,
                    RequestState.WAITING_CPU_POST, RequestState.EXECUTING_CPU_POST, "cpu_post",
                )
        else:
            if req.cpu_pre > 0.0 or req.io_delay > 0.0 or req.cpu_post > 0.0:
                await self._acquire_worker(req, worker_id, RequestState.WAITING_CPU_PRE)
                try:
                    if req.cpu_pre > 0.0:
                        await self._run_cpu_phase(
                            req, req.cpu_pre, RequestState.EXECUTING_CPU_PRE, "cpu_pre"
                        )
                    if req.io_delay > 0.0:
                        await self._run_io_phase(req)
                    if req.cpu_post > 0.0:
                        await self._run_cpu_phase(
                            req, req.cpu_post, RequestState.EXECUTING_CPU_POST, "cpu_post"
                        )
                finally:
                    self._release_worker(req, worker_id)
