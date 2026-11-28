"""Poisson + Exponential workload generators with deterministic per-scenario RNG streams."""

from __future__ import annotations

import hashlib
import random
from typing import List, Optional

from ..models.request import Request, RequestType


class WorkloadGenerator:
    """
    Generates synthetic request arrival traces and CPU/I/O service demands
    matching CO3007 Scenarios TH1, TH2, and TH3.
    """

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.rng = random.Random(seed)

    @staticmethod
    def derive_seed(base_seed: int, *tags: object) -> int:
        """
        Derive an independent deterministic 64-bit integer seed from ``base_seed``
        and scenario tags so different arrival rates or scenarios do not reuse
        identical random draws while enabling paired Common Random Numbers across runtimes.
        """
        norm_tags = []
        for t in tags:
            if isinstance(t, float) and t.is_integer():
                norm_tags.append(str(int(t)))
            else:
                norm_tags.append(str(t))
        payload = "|".join([str(base_seed), *norm_tags]).encode("utf-8")
        digest = hashlib.blake2b(payload, digest_size=8).digest()
        return int.from_bytes(digest, "big")

    @staticmethod
    def clone_workload(workload: List[Request]) -> List[Request]:
        """Return clean unstarted Request clones for Common Random Numbers (CRN)."""
        return [req.clone() for req in workload]

    def _should_continue(
        self, count: int, current_time: float, num_requests: Optional[int], until_time: Optional[float]
    ) -> bool:
        if until_time is not None and current_time > until_time:
            return False
        if num_requests is not None and count >= num_requests:
            return False
        return True

    def generate_th1(
        self,
        arrival_rate: float,
        num_requests: Optional[int] = None,
        mu_io: float = 50.0,
        until_time: Optional[float] = None,
    ) -> List[Request]:
        """
        TH1: 100% I/O-bound workload.
        Poisson arrivals at rate ``arrival_rate`` (req/s), Exponential I/O demand Exp(mu_io).
        Default mu_io=50.0 => mean I/O duration = 20 ms.
        """
        if num_requests is None and until_time is None:
            raise ValueError("Provide either num_requests or until_time.")
        requests: List[Request] = []
        current_time = 0.0
        req_id = 0
        while True:
            current_time += self.rng.expovariate(arrival_rate)
            if not self._should_continue(req_id, current_time, num_requests, until_time):
                break
            io_delay = self.rng.expovariate(mu_io)
            requests.append(
                Request(
                    id=req_id,
                    arrival_time=current_time,
                    req_type=RequestType.IO_BOUND,
                    cpu_pre=0.0,
                    io_delay=io_delay,
                    cpu_post=0.0,
                )
            )
            req_id += 1
        return requests

    def generate_th2(
        self,
        arrival_rate: float,
        num_requests: Optional[int] = None,
        mu_cpu: float = 20.0,
        until_time: Optional[float] = None,
    ) -> List[Request]:
        """
        TH2: 100% CPU-bound workload.
        Poisson arrivals at rate ``arrival_rate`` (req/s), Exponential CPU burst Exp(mu_cpu).
        Default mu_cpu=20.0 => mean CPU service time = 50 ms.
        """
        if num_requests is None and until_time is None:
            raise ValueError("Provide either num_requests or until_time.")
        requests: List[Request] = []
        current_time = 0.0
        req_id = 0
        while True:
            current_time += self.rng.expovariate(arrival_rate)
            if not self._should_continue(req_id, current_time, num_requests, until_time):
                break
            cpu_time = self.rng.expovariate(mu_cpu)
            requests.append(
                Request(
                    id=req_id,
                    arrival_time=current_time,
                    req_type=RequestType.CPU_BOUND,
                    cpu_pre=cpu_time,
                    io_delay=0.0,
                    cpu_post=0.0,
                )
            )
            req_id += 1
        return requests

    def generate_th3(
        self,
        arrival_rate: float,
        num_requests: Optional[int] = None,
        io_ratio: float = 0.8,
        mu_io: float = 50.0,
        mu_cpu: float = 20.0,
        io_cpu_pre: float = 0.001,
        io_cpu_post: float = 0.001,
        until_time: Optional[float] = None,
    ) -> List[Request]:
        """
        TH3: Mixed workload (default 80% I/O-bound + 20% CPU-bound).
        - IO_BOUND: cpu_pre (1 ms) -> io_delay ~ Exp(mu_io) -> cpu_post (1 ms)
        - CPU_BOUND: cpu_pre ~ Exp(mu_cpu) (mean 50 ms), no I/O
        Mean CPU work per request: 0.8*(0.002) + 0.2*(0.050) = 0.0116 s (c=1 cap ~86.2 req/s).
        Mean total work (if blocking I/O): 0.8*(0.022) + 0.2*(0.050) = 0.0276 s (c=1 cap ~36.2 req/s).
        """
        if num_requests is None and until_time is None:
            raise ValueError("Provide either num_requests or until_time.")
        requests: List[Request] = []
        current_time = 0.0
        req_id = 0
        while True:
            current_time += self.rng.expovariate(arrival_rate)
            if not self._should_continue(req_id, current_time, num_requests, until_time):
                break
            is_io = self.rng.random() < io_ratio
            if is_io:
                io_delay = self.rng.expovariate(mu_io)
                req = Request(
                    id=req_id,
                    arrival_time=current_time,
                    req_type=RequestType.IO_BOUND,
                    cpu_pre=io_cpu_pre,
                    io_delay=io_delay,
                    cpu_post=io_cpu_post,
                )
            else:
                cpu_time = self.rng.expovariate(mu_cpu)
                req = Request(
                    id=req_id,
                    arrival_time=current_time,
                    req_type=RequestType.CPU_BOUND,
                    cpu_pre=cpu_time,
                    io_delay=0.0,
                    cpu_post=0.0,
                )
            requests.append(req)
            req_id += 1
        return requests
