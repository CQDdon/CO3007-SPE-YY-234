"""Virtual-time asyncio Discrete-Event Simulation engine backed by PriorityQueue (LadderQueue)."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Deque, Dict, List, Optional, Set, Tuple

from bkitevsim.core.event import Event
from bkitevsim.queues.priority_queue import PriorityQueue
from ..models.event_types import SimEventType
from ..models.request import Request, RequestState


# Deterministic priority tiers when multiple events share identical timestamps:
# Completions free resources before warmup resets or new arrivals claim slots.
_PRIO_COMPLETE = 0
_PRIO_WARMUP = 1
_PRIO_ARRIVAL = 2


class BaseSimulator:
    """
    Base discrete-event simulator using Python ``asyncio`` coroutines driven
    strictly by virtual simulation time stored in ``PriorityQueue`` (LadderQueue).

    Supports:
    - Bounded CPU pool (``cpu_slots``) with a shared FIFO ready queue.
    - Bounded I/O concurrency pool (``io_slots``) with O(1) FIFO deque queueing.
    - Causal isolation between worker-pool concurrency (``cpu_slots``) and I/O
      scheduling policy (``yield_on_io=True`` async release vs ``False`` blocking hold).
    - Synchronized warm-up reset (``WARMUP_END``) and fixed time horizon cutoff
      (``until_time``) with accurate continuous-time integral and backlog accounting.
    """

    def __init__(
        self,
        name: str,
        cpu_slots: int = 1,
        io_slots: Optional[int] = 1000,
        yield_on_io: bool = True,
        bucket_width: float = 0.01,
        warmup_time: float = 0.0,
        record_trace: bool = False,
    ) -> None:
        if cpu_slots < 1:
            raise ValueError(f"cpu_slots must be >= 1, got {cpu_slots}")
        if io_slots is not None and io_slots < 1:
            raise ValueError(f"io_slots must be >= 1 or None (unbounded), got {io_slots}")
        if warmup_time < 0.0:
            raise ValueError(f"warmup_time must be >= 0, got {warmup_time}")

        self.name = name
        self.cpu_slots = cpu_slots
        self.io_slots = io_slots
        self.yield_on_io = yield_on_io
        self.bucket_width = bucket_width
        self.warmup_time = warmup_time
        self.record_trace = record_trace

        self.event_queue: PriorityQueue[Event] = PriorityQueue(bucket_width=self.bucket_width)
        self.cpu_queue: Deque[Tuple[Request, asyncio.Future]] = deque()
        self.io_queue: Deque[Tuple[Request, asyncio.Future]] = deque()

        self.active_cpu_requests: Dict[int, Request] = {}
        self.active_io_requests: Dict[int, Request] = {}
        self.completed_requests: List[Request] = []
        self.window_completed_requests: List[Request] = []
        self.all_requests: List[Request] = []
        self._pending_arrivals: Deque[Request] = deque()
        self._stream_inflight: Optional[Request] = None
        self._shutting_down: bool = False

        self.current_time: float = 0.0
        self.last_event_time: float = 0.0
        self.sim_start_time: float = 0.0
        self.window_start_time: float = 0.0
        self.sim_end_time: float = 0.0
        self.in_measurement_window: bool = warmup_time == 0.0

        # Continuous-time area accumulators (integrated over active window)
        self.area_requests: float = 0.0
        self.area_cpu_busy: float = 0.0
        self.area_cpu_compute: float = 0.0
        self.area_io_busy: float = 0.0
        self.area_cpu_queue: float = 0.0
        self.area_io_queue: float = 0.0

        # System counters & accounting
        self.active_in_system_count: int = 0
        self.active_cpu_compute_count: int = 0
        self.n_left: int = 0
        self.window_arrivals: int = 0
        self.window_completions: int = 0
        self.events_processed: int = 0
        self.event_counts: Dict[str, int] = {e.value: 0 for e in SimEventType}
        self.event_trace: List[Tuple[float, str, Optional[int]]] = []

        # Virtual-time coroutine orchestration state (set per asyncio.run call)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._seq: int = 0
        self._ready_count: int = 0
        self._active_tasks: Set[asyncio.Task] = set()
        self._last_dispatched_ts: float = 0.0

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    def _record_event(self, event_type: SimEventType, req_id: Optional[int] = None) -> None:
        key = event_type.value
        self.event_counts[key] = self.event_counts.get(key, 0) + 1
        if self.record_trace:
            self.event_trace.append((self.current_time, key, req_id))

    def schedule_request(self, request: Request) -> None:
        """Schedule a request arrival into the PriorityQueue."""
        if request.arrival_time < 0:
            raise ValueError(f"Request {request.id} has negative arrival_time {request.arrival_time}")
        self.all_requests.append(request)
        self.event_queue.push(
            Event(
                timestamp=request.arrival_time,
                sender_id=_PRIO_ARRIVAL,
                receiver_id=self._next_seq(),
                event_type=SimEventType.ARRIVAL.value,
                payload=request,
            )
        )

    def _pump_stream_arrival(self) -> None:
        """Push only the next batch arrival into PriorityQueue to keep calendar O(active)."""
        if self._stream_inflight is None and self._pending_arrivals:
            nxt = self._pending_arrivals.popleft()
            if nxt.arrival_time < 0:
                raise ValueError(f"Request {nxt.id} has negative arrival_time {nxt.arrival_time}")
            self._stream_inflight = nxt
            self.event_queue.push(
                Event(
                    timestamp=nxt.arrival_time,
                    sender_id=_PRIO_ARRIVAL,
                    receiver_id=self._next_seq(),
                    event_type=SimEventType.ARRIVAL.value,
                    payload=nxt,
                )
            )

    def add_workload(self, requests: List[Request]) -> None:
        """Register batch workload for lazy arrival dispatch ordered by arrival time."""
        self.all_requests.extend(requests)
        self._pending_arrivals.extend(requests)

    def _current_cpu_queue_len(self) -> int:
        """Total number of requests currently waiting for CPU execution."""
        return len(self.cpu_queue)

    def _update_integrals(self, target_time: float) -> None:
        """Integrate time-averaged queue lengths, system count, and resource occupancy."""
        dt = target_time - self.last_event_time
        if dt > 0.0:
            self.area_requests += self.active_in_system_count * dt
            self.area_cpu_busy += len(self.active_cpu_requests) * dt
            self.area_cpu_compute += self.active_cpu_compute_count * dt
            self.area_io_busy += len(self.active_io_requests) * dt
            self.area_cpu_queue += self._current_cpu_queue_len() * dt
            self.area_io_queue += len(self.io_queue) * dt
        self.last_event_time = target_time

    def _reset_window_stats(self, at_time: float) -> None:
        """Reset cumulative integrals cleanly at the end of warm-up."""
        self.area_requests = 0.0
        self.area_cpu_busy = 0.0
        self.area_cpu_compute = 0.0
        self.area_io_busy = 0.0
        self.area_cpu_queue = 0.0
        self.area_io_queue = 0.0
        self.window_arrivals = 0
        self.window_completions = 0
        self.window_completed_requests.clear()
        self.window_start_time = at_time
        self.in_measurement_window = True

    async def _sleep_virtual(self, duration: float, event_type: SimEventType, req: Request) -> None:
        """Suspend the coroutine for ``duration`` virtual seconds scheduled in PriorityQueue."""
        if duration < 0.0:
            raise ValueError(f"Negative service duration {duration} for request {req.id}")
        if duration == 0.0:
            return
        assert self._loop is not None
        fut = self._loop.create_future()
        target_time = self.current_time + duration
        self.event_queue.push(
            Event(
                timestamp=target_time,
                sender_id=_PRIO_COMPLETE,
                receiver_id=self._next_seq(),
                event_type=event_type.value,
                payload=(req, fut),
            )
        )
        # Transition coroutine from active-ready to event-suspended before awaiting
        self._ready_count -= 1
        try:
            await fut
        except asyncio.CancelledError:
            self._ready_count += 1  # Compensate finally decrement when canceled cleanly
            raise

    async def _acquire_cpu(self, req: Request, waiting_state: RequestState) -> None:
        """Acquire a CPU slot or wait in the shared FIFO ready queue."""
        if len(self.active_cpu_requests) < self.cpu_slots:
            self.active_cpu_requests[req.id] = req
            self._record_event(SimEventType.CPU_START, req.id)
            return

        req.state = waiting_state
        wait_start = self.current_time
        assert self._loop is not None
        fut = self._loop.create_future()
        self.cpu_queue.append((req, fut))
        self._ready_count -= 1
        try:
            woke_at = await fut
        except asyncio.CancelledError:
            self._ready_count += 1
            raise
        req.wait_cpu += max(0.0, woke_at - wait_start)
        self._record_event(SimEventType.CPU_START, req.id)

    def _release_cpu(self, req: Request) -> None:
        """Release a CPU slot and wake the next ready request in FIFO order."""
        if self._shutting_down:
            return
        self.active_cpu_requests.pop(req.id, None)
        if self.cpu_queue and len(self.active_cpu_requests) < self.cpu_slots:
            next_req, next_fut = self.cpu_queue.popleft()
            self.active_cpu_requests[next_req.id] = next_req
            if not next_fut.done():
                self._ready_count += 1
                next_fut.set_result(self.current_time)

    async def _acquire_io(self, req: Request) -> None:
        """Acquire an I/O concurrency slot or wait in O(1) FIFO ``io_queue``."""
        if self.io_slots is None or len(self.active_io_requests) < self.io_slots:
            self.active_io_requests[req.id] = req
            self._record_event(SimEventType.IO_START, req.id)
            return

        req.state = RequestState.WAITING_IO
        wait_start = self.current_time
        assert self._loop is not None
        fut = self._loop.create_future()
        self.io_queue.append((req, fut))
        self._ready_count -= 1
        try:
            woke_at = await fut
        except asyncio.CancelledError:
            self._ready_count += 1
            raise
        req.wait_io += max(0.0, woke_at - wait_start)
        self._record_event(SimEventType.IO_START, req.id)

    def _release_io(self, req: Request) -> None:
        """Release I/O slot and wake next queued I/O request in strict FIFO order."""
        if self._shutting_down:
            return
        self.active_io_requests.pop(req.id, None)
        if self.io_queue and (self.io_slots is None or len(self.active_io_requests) < self.io_slots):
            next_req, next_fut = self.io_queue.popleft()
            self.active_io_requests[next_req.id] = next_req
            if not next_fut.done():
                self._ready_count += 1
                next_fut.set_result(self.current_time)

    async def _run_cpu_phase(
        self, req: Request, duration: float, exec_state: RequestState, ts_key: str
    ) -> None:
        """Run one CPU execution burst on an already-acquired CPU worker."""
        req.state = exec_state
        req.timestamps[f"{ts_key}_start"] = self.current_time
        req.current_cpu_remaining = duration
        self.active_cpu_compute_count += 1
        try:
            await self._sleep_virtual(duration, SimEventType.CPU_COMPLETE, req)
            req.current_cpu_remaining = 0.0
            req.timestamps[f"{ts_key}_end"] = self.current_time
            self._record_event(SimEventType.CPU_COMPLETE, req.id)
        finally:
            self.active_cpu_compute_count -= 1

    async def _run_io_phase(self, req: Request) -> None:
        """Acquire I/O slot, sleep for ``io_delay`` virtual seconds, and release slot."""
        await self._acquire_io(req)
        try:
            req.state = RequestState.EXECUTING_IO
            req.timestamps["io_start"] = self.current_time
            await self._sleep_virtual(req.io_delay, SimEventType.IO_COMPLETE, req)
            req.timestamps["io_end"] = self.current_time
            self._record_event(SimEventType.IO_COMPLETE, req.id)
        finally:
            self._release_io(req)

    async def _run_cpu_burst(
        self, req: Request, duration: float, waiting_state: RequestState,
        exec_state: RequestState, ts_key: str,
    ) -> None:
        """Common CPU phase mechanics using the shared FIFO ready queue."""
        await self._acquire_cpu(req, waiting_state)
        try:
            await self._run_cpu_phase(req, duration, exec_state, ts_key)
        finally:
            self._release_cpu(req)

    async def _run_request_phases(self, req: Request) -> None:
        """Default Node/legacy policy, including the blocking sensitivity case."""
        if self.yield_on_io:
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
        else:
            # Blocking sensitivity baseline: hold one slot across I/O.
            if req.cpu_pre > 0.0 or req.io_delay > 0.0 or req.cpu_post > 0.0:
                await self._acquire_cpu(req, RequestState.WAITING_CPU_PRE)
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
                    self._release_cpu(req)

    async def _process_request(self, req: Request) -> None:
        """Common request completion and cancellation accounting."""
        completed = False
        try:
            await self._run_request_phases(req)

            req.state = RequestState.COMPLETED
            req.timestamps["finish"] = self.current_time
            self.active_in_system_count -= 1
            self.completed_requests.append(req)
            if self.in_measurement_window:
                req.completed_in_window = True
                self.window_completions += 1
                self.window_completed_requests.append(req)
            self._record_event(SimEventType.REQUEST_FINISH, req.id)
            completed = True
        except asyncio.CancelledError:
            # Cleanly halted at until_time or max_events horizon; request remains in n_left
            if not completed:
                return
        finally:
            self._ready_count -= 1

    async def _drain_ready_coroutines(self) -> None:
        """Let all runnable coroutine turns settle onto PriorityQueue or FIFO deques."""
        while self._ready_count > 0:
            await asyncio.sleep(0)

    async def _run_async(
        self, max_events: Optional[int] = None, until_time: Optional[float] = None
    ) -> List[Request]:
        """Core virtual-time event dispatcher driving ``asyncio`` request coroutines."""
        self._loop = asyncio.get_running_loop()
        self._ready_count = 0
        self._shutting_down = False

        if self._pending_arrivals:
            self._pending_arrivals = deque(
                sorted(self._pending_arrivals, key=lambda r: (r.arrival_time, r.id))
            )
            if self._stream_inflight is None:
                self._pump_stream_arrival()

        if until_time is not None:
            if until_time < 0.0:
                raise ValueError(f"until_time must be >= 0, got {until_time}")
            if self.warmup_time >= until_time:
                raise ValueError(
                    f"warmup_time ({self.warmup_time}) must be < until_time ({until_time})"
                )

        if self.event_queue.is_empty():
            self.sim_start_time = 0.0
            self.window_start_time = min(self.warmup_time, until_time) if until_time is not None else self.warmup_time
            self.sim_end_time = until_time if until_time is not None else 0.0
            return self.completed_requests

        first_ts = self.event_queue.peek_priority() or 0.0
        self.sim_start_time = 0.0 if until_time is not None else first_ts
        self.current_time = self.sim_start_time
        self.last_event_time = self.sim_start_time
        self._last_dispatched_ts = self.sim_start_time

        if self.warmup_time > 0.0:
            self.in_measurement_window = False
            self.window_start_time = self.warmup_time
            self.event_queue.push(
                Event(
                    timestamp=self.warmup_time,
                    sender_id=_PRIO_WARMUP,
                    receiver_id=self._next_seq(),
                    event_type=SimEventType.WARMUP_END.value,
                    payload=None,
                )
            )
        else:
            self.in_measurement_window = True
            self.window_start_time = self.sim_start_time

        try:
            while not self.event_queue.is_empty():
                if max_events is not None and self.events_processed >= max_events:
                    break

                peek_ts = self.event_queue.peek_priority()
                if peek_ts is None:
                    break
                if until_time is not None and peek_ts > until_time:
                    self._update_integrals(until_time)
                    self.current_time = until_time
                    break

                event: Event = self.event_queue.pop()
                if event.timestamp < self._last_dispatched_ts - 1e-12:
                    raise RuntimeError(
                        f"Non-monotonic event timestamp: {event.timestamp} < {self._last_dispatched_ts}"
                    )
                self._last_dispatched_ts = event.timestamp
                self._update_integrals(event.timestamp)
                self.current_time = event.timestamp
                self.events_processed += 1

                if event.event_type == SimEventType.ARRIVAL.value:
                    req: Request = event.payload
                    if req is self._stream_inflight:
                        self._stream_inflight = None
                        self._pump_stream_arrival()
                    req.timestamps["arrival"] = self.current_time
                    self.active_in_system_count += 1
                    if self.in_measurement_window:
                        req.arrived_in_window = True
                        self.window_arrivals += 1
                    self._record_event(SimEventType.ARRIVAL, req.id)
                    self._ready_count += 1
                    task = asyncio.create_task(self._process_request(req))
                    self._active_tasks.add(task)
                    task.add_done_callback(self._active_tasks.discard)
                elif event.event_type == SimEventType.WARMUP_END.value:
                    self._reset_window_stats(self.current_time)
                    self._record_event(SimEventType.WARMUP_END, None)
                else:
                    # Wake virtual-time sleep Future (CPU_COMPLETE / IO_COMPLETE)
                    _, fut = event.payload
                    if not fut.done():
                        self._ready_count += 1
                        fut.set_result(self.current_time)

                if self._ready_count > 0:
                    await self._drain_ready_coroutines()

            # If workload exhausted before until_time, advance empty-system clock to until_time
            if until_time is not None and self.current_time < until_time and max_events is None:
                self._update_integrals(until_time)
                self.current_time = until_time

            self.sim_end_time = self.current_time
            self.n_left = self.active_in_system_count
        finally:
            self._shutting_down = True
            pending = [t for t in self._active_tasks if not t.done()]
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            self._active_tasks.clear()
            self._loop = None

        return self.completed_requests

    def run(
        self, max_events: Optional[int] = None, until_time: Optional[float] = None
    ) -> List[Request]:
        """Run the discrete-event simulation synchronously wrapping the asyncio loop."""
        return asyncio.run(self._run_async(max_events=max_events, until_time=until_time))
