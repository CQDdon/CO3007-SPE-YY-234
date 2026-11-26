from enum import Enum, auto


class SimEventType(Enum):
    """Event types in the discrete-event simulation."""
    ARRIVAL = "ARRIVAL"                   # New request enters the system
    CPU_START = "CPU_START"               # Request gets allocated CPU slot
    CPU_COMPLETE = "CPU_COMPLETE"         # Request finishes a CPU phase
    IO_START = "IO_START"                 # Request begins I/O operation
    IO_COMPLETE = "IO_COMPLETE"           # Request finishes I/O operation
    REQUEST_FINISH = "REQUEST_FINISH"     # Request completely finished
