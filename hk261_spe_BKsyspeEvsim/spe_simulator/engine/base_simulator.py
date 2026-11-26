from typing import List, Optional, Dict, Any
from collections import deque
import sys
import os

# Ensure bkitevsim can be found
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from bkitevsim.core.event import Event
from bkitevsim.queues.priority_queue import PriorityQueue
from ..models.event_types import SimEventType
from ..models.request import Request, RequestState, RequestType


class BaseSimulator:
    """
    Base Discrete-Event Simulator engine for web runtime performance evaluation.
    Tracks virtual simulation time, priority event queue, CPU ready queue, and I/O channels.
    """
    def __init__(
        self,
        name: str,
        cpu_slots: int = 1,
        io_slots: int = 1000,
        bucket_width: float = 0.01
    ):
        self.name = name
        self.cpu_slots = cpu_slots
        self.io_slots = io_slots
        self.bucket_width = bucket_width

        # Event Queue using fixed PriorityQueue (LadderQueue internally)
        self.event_queue = PriorityQueue(bucket_width=self.bucket_width)

        # Queues and states
        self.ready_queue: List[Request] = []
        self.active_cpu_requests: List[Request] = []
        self.active_io_requests: List[Request] = []
        self.completed_requests: List[Request] = []
        self.all_requests: List[Request] = []

        # Virtual time
        self.current_time: float = 0.0
        self.last_event_time: float = 0.0
        self.sim_start_time: float = 0.0
        self.sim_end_time: float = 0.0

        # State integral accumulators for Little's Law and Utilization calculation
        # Area under curve N(t) (total requests currently in system)
        self.area_requests: float = 0.0
        # Area under curve B_cpu(t) (number of busy CPU workers)
        self.area_cpu_busy: float = 0.0
        # Area under curve B_io(t) (number of active I/O tasks)
        self.area_io_busy: float = 0.0
        # Area under curve Q_cpu(t) (requests waiting in CPU queue)
        self.area_cpu_queue: float = 0.0

    def reset(self):
        """Reset the simulator state."""
        self.event_queue.clear()
        self.ready_queue.clear()
        self.active_cpu_requests.clear()
        self.active_io_requests.clear()
        self.completed_requests.clear()
        self.all_requests.clear()
        self.current_time = 0.0
        self.last_event_time = 0.0
        self.sim_start_time = 0.0
        self.sim_end_time = 0.0
        self.area_requests = 0.0
        self.area_cpu_busy = 0.0
        self.area_io_busy = 0.0
        self.area_cpu_queue = 0.0

    def schedule_event(self, timestamp: float, event_type: SimEventType, payload: Any):
        """Schedule a future event in the priority event queue."""
        event = Event(
            timestamp=timestamp,
            sender_id=0,
            receiver_id=0,
            event_type=event_type.value,
            payload=payload
        )
        self.event_queue.push(event)

    def load_workload(self, requests: List[Request]):
        """Load requests into the simulator and schedule their arrivals."""
        self.reset()
        self.all_requests = requests
        for req in requests:
            self.schedule_event(req.arrival_time, SimEventType.ARRIVAL, req)

    def _update_integrals(self, new_time: float):
        """Update time-integrated metrics over time slice [self.current_time, new_time]."""
        dt = new_time - self.current_time
        if dt > 0:
            n_in_system = len(self.active_cpu_requests) + len(self.active_io_requests) + len(self.ready_queue)
            self.area_requests += n_in_system * dt
            self.area_cpu_busy += len(self.active_cpu_requests) * dt
            self.area_io_busy += len(self.active_io_requests) * dt
            self.area_cpu_queue += len(self.ready_queue) * dt

    def run(self, max_events: Optional[int] = None, until_time: Optional[float] = None) -> List[Request]:
        """Execute the discrete-event simulation until empty or limit reached."""
        event_count = 0
        if not self.event_queue.is_empty():
            self.sim_start_time = self.event_queue.peek_priority()
            self.current_time = self.sim_start_time

        while not self.event_queue.is_empty():
            if max_events and event_count >= max_events:
                break

            peek_ts = self.event_queue.peek_priority()
            if until_time and peek_ts > until_time:
                break

            event: Event = self.event_queue.pop()
            event_count += 1

            # Advance virtual time and update continuous statistics
            self._update_integrals(event.timestamp)
            self.current_time = event.timestamp

            # Dispatch event
            self._handle_event(event)

        self.sim_end_time = self.current_time
        return self.completed_requests

    def _handle_event(self, event: Event):
        """Route event to specific handler based on event type."""
        e_type = event.event_type
        req: Request = event.payload

        if e_type == SimEventType.ARRIVAL.value:
            self._on_arrival(req)
        elif e_type == SimEventType.CPU_COMPLETE.value:
            self._on_cpu_complete(req)
        elif e_type == SimEventType.IO_COMPLETE.value:
            self._on_io_complete(req)

    def _on_arrival(self, req: Request):
        """Handle request arrival."""
        req.timestamps["arrival"] = self.current_time
        if req.cpu_pre > 0:
            req.state = RequestState.WAITING_CPU_PRE
            self.ready_queue.append(req)
            self._try_schedule_cpu()
        elif req.io_delay > 0:
            # Direct I/O entry without pre-CPU
            self._start_io(req)
        else:
            # Edge case: zero CPU and zero IO
            req.state = RequestState.COMPLETED
            req.timestamps["finish"] = self.current_time
            self.completed_requests.append(req)

    def _start_io(self, req: Request):
        """Begin asynchronous I/O execution."""
        req.state = RequestState.EXECUTING_IO
        req.timestamps["io_start"] = self.current_time
        req.timestamps["io_end"] = self.current_time + req.io_delay
        self.active_io_requests.append(req)
        self.schedule_event(self.current_time + req.io_delay, SimEventType.IO_COMPLETE, req)

    def _on_cpu_complete(self, req: Request):
        """Handle completion of a CPU execution burst."""
        if req in self.active_cpu_requests:
            self.active_cpu_requests.remove(req)

        if req.state == RequestState.EXECUTING_CPU_PRE:
            req.timestamps["cpu_pre_end"] = self.current_time
            if req.io_delay > 0:
                self._start_io(req)
            else:
                # Finished CPU-bound request
                req.state = RequestState.COMPLETED
                req.timestamps["finish"] = self.current_time
                self.completed_requests.append(req)
        elif req.state == RequestState.EXECUTING_CPU_POST:
            req.timestamps["cpu_post_end"] = self.current_time
            req.state = RequestState.COMPLETED
            req.timestamps["finish"] = self.current_time
            self.completed_requests.append(req)

        # Worker slot freed: schedule next ready request
        self._try_schedule_cpu()

    def _on_io_complete(self, req: Request):
        """Handle completion of an I/O operation."""
        if req in self.active_io_requests:
            self.active_io_requests.remove(req)
        req.timestamps["io_end"] = self.current_time

        if req.cpu_post > 0:
            req.state = RequestState.WAITING_CPU_POST
            self.ready_queue.append(req)
            self._try_schedule_cpu()
        else:
            # Finished I/O request without post-processing
            req.state = RequestState.COMPLETED
            req.timestamps["finish"] = self.current_time
            self.completed_requests.append(req)

    def _try_schedule_cpu(self):
        """Allocate available CPU worker slots to waiting requests in FIFO order."""
        while len(self.active_cpu_requests) < self.cpu_slots and self.ready_queue:
            req = self.ready_queue.pop(0)
            self.active_cpu_requests.append(req)

            if req.state in (RequestState.ARRIVED, RequestState.WAITING_CPU_PRE):
                req.state = RequestState.EXECUTING_CPU_PRE
                req.timestamps["cpu_pre_start"] = self.current_time
                self.schedule_event(self.current_time + req.cpu_pre, SimEventType.CPU_COMPLETE, req)
            elif req.state == RequestState.WAITING_CPU_POST:
                req.state = RequestState.EXECUTING_CPU_POST
                req.timestamps["cpu_post_start"] = self.current_time
                self.schedule_event(self.current_time + req.cpu_post, SimEventType.CPU_COMPLETE, req)
