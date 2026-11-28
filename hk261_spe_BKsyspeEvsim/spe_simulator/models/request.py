"""Request models and lifecycle states for discrete-event simulation."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional


class RequestType(Enum):
    """Workload classification for incoming requests."""

    IO_BOUND = "IO_BOUND"
    CPU_BOUND = "CPU_BOUND"


class RequestState(Enum):
    """Lifecycle states of a request within the simulated runtime."""

    ARRIVED = "ARRIVED"
    WAITING_CPU_PRE = "WAITING_CPU_PRE"
    EXECUTING_CPU_PRE = "EXECUTING_CPU_PRE"
    WAITING_IO = "WAITING_IO"
    EXECUTING_IO = "EXECUTING_IO"
    WAITING_CPU_POST = "WAITING_CPU_POST"
    EXECUTING_CPU_POST = "EXECUTING_CPU_POST"
    COMPLETED = "COMPLETED"


@dataclass
class Request:
    """Represents a single incoming HTTP/RPC request processed by the runtime."""

    id: int
    arrival_time: float
    req_type: RequestType
    cpu_pre: float = 0.0
    io_delay: float = 0.0
    cpu_post: float = 0.0
    state: RequestState = RequestState.ARRIVED
    current_cpu_remaining: float = 0.0
    timestamps: Dict[str, float] = field(default_factory=dict)
    wait_cpu: float = 0.0
    wait_io: float = 0.0
    arrived_in_window: bool = False
    completed_in_window: bool = False

    @property
    def service_time(self) -> float:
        """Total intrinsic CPU + I/O service demand in seconds."""
        return self.cpu_pre + self.io_delay + self.cpu_post

    @property
    def total_cpu_time(self) -> float:
        """Total intrinsic CPU service demand in seconds."""
        return self.cpu_pre + self.cpu_post

    @property
    def finish_time(self) -> Optional[float]:
        """Simulation timestamp when request finished, or None if incomplete."""
        return self.timestamps.get("finish")

    @property
    def response_time(self) -> Optional[float]:
        """Total sojourn time (finish_time - arrival_time) in seconds."""
        finish = self.finish_time
        if finish is None:
            return None
        return finish - self.arrival_time

    @property
    def waiting_time(self) -> Optional[float]:
        """Total queueing wait time (CPU wait + I/O wait) in seconds."""
        if self.finish_time is None:
            return None
        return self.wait_cpu + self.wait_io

    def clone(self) -> "Request":
        """Return a fresh unstarted copy for Common Random Numbers comparisons."""
        return Request(
            id=self.id,
            arrival_time=self.arrival_time,
            req_type=self.req_type,
            cpu_pre=self.cpu_pre,
            io_delay=self.io_delay,
            cpu_post=self.cpu_post,
        )
