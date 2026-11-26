from .base_simulator import BaseSimulator


class NodeSimulator(BaseSimulator):
    """
    Node.js Simulation Model.
    Single-threaded event loop (c = 1 CPU slot).
    I/O tasks are non-blocking via OS / libuv; CPU tasks run strictly sequentially on the single thread.
    """
    def __init__(self, bucket_width: float = 0.01):
        super().__init__(name="Node.js", cpu_slots=1, io_slots=1000, bucket_width=bucket_width)
