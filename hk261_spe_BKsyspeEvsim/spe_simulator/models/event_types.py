"""Simulation event types for the discrete-event engine."""

from enum import Enum


class SimEventType(Enum):
    """Event types in the discrete-event simulation."""

    ARRIVAL = "ARRIVAL"               # New request enters the system
    WARMUP_END = "WARMUP_END"         # Warm-up period ends; measurement window starts
    CPU_START = "CPU_START"           # Request gets allocated CPU worker slot
    CPU_COMPLETE = "CPU_COMPLETE"     # Request finishes a CPU phase
    IO_START = "IO_START"             # Request gets allocated I/O slot
    IO_COMPLETE = "IO_COMPLETE"       # Request finishes I/O operation
    REQUEST_FINISH = "REQUEST_FINISH" # Request completely finished all phases
