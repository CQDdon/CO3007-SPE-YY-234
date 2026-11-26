from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, Optional


class RequestType(Enum):
    IO_BOUND = "IO_BOUND"
    CPU_BOUND = "CPU_BOUND"


class RequestState(Enum):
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
    """Represents an HTTP request traversing the system."""
    id: int
    arrival_time: float
    req_type: RequestType
    cpu_pre: float = 0.0     # CPU time before I/O (e.g. routing/dispatch)
    io_delay: float = 0.0    # Asynchronous I/O duration
    cpu_post: float = 0.0   # CPU time after I/O (e.g. JSON serialization)

    # State tracking
    state: RequestState = RequestState.ARRIVED
    current_cpu_remaining: float = 0.0

    # Timestamps for detailed analytics
    timestamps: Dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        if not self.timestamps:
            self.timestamps = {
                "arrival": self.arrival_time,
                "cpu_pre_start": None,
                "cpu_pre_end": None,
                "io_start": None,
                "io_end": None,
                "cpu_post_start": None,
                "cpu_post_end": None,
                "finish": None,
            }

    @property
    def total_service_time(self) -> float:
        """Total processing time needed across CPU and I/O."""
        return self.cpu_pre + self.io_delay + self.cpu_post

    @property
    def response_time(self) -> Optional[float]:
        """Total turnaround time in the system (r = finish - arrival)."""
        fin = self.timestamps.get("finish")
        if fin is not None:
            return fin - self.arrival_time
        return None

    @property
    def waiting_time(self) -> Optional[float]:
        """Total waiting time in queues (w = response_time - service_time)."""
        r = self.response_time
        if r is not None:
            return max(0.0, r - self.total_service_time)
        return None
