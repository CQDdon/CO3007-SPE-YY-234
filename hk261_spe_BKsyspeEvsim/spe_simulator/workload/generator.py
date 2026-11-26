import random
import copy
from typing import List, Tuple
from ..models.request import Request, RequestType, RequestState


class WorkloadGenerator:
    """
    Workload generator for Discrete-Event Simulation.
    Generates Poisson arrivals and Exponential service times with reproducible random seeds.
    """
    def __init__(self, seed: int = 42):
        self.seed = seed
        self.rng = random.Random(seed)

    def reseed(self, seed: int):
        self.seed = seed
        self.rng = random.Random(seed)

    def generate_th1(
        self,
        n_requests: int,
        arrival_rate: float,
        mu_io: float = 50.0,
        seed: int = None
    ) -> List[Request]:
        """
        TH1: 100% I/O tasks.
        Arrival: Poisson process with rate lambda (arrival_rate).
        I/O service: Exp(mu_io=50 req/s), mean = 20ms.
        CPU overhead: 0 (pure async I/O channels as designed in Table 5.1a).
        """
        rng = random.Random(seed if seed is not None else self.seed)
        requests = []
        current_time = 0.0

        for i in range(n_requests):
            inter_arrival = rng.expovariate(arrival_rate)
            current_time += inter_arrival
            io_dur = rng.expovariate(mu_io)

            req = Request(
                id=i,
                arrival_time=current_time,
                req_type=RequestType.IO_BOUND,
                cpu_pre=0.0,
                io_delay=io_dur,
                cpu_post=0.0
            )
            requests.append(req)

        return requests

    def generate_th2(
        self,
        n_requests: int,
        arrival_rate: float,
        mu_cpu: float = 20.0,
        seed: int = None
    ) -> List[Request]:
        """
        TH2: 100% CPU tasks.
        Arrival: Poisson process with rate lambda (arrival_rate).
        CPU service: Exp(mu_cpu=20 req/s), mean = 50ms.
        I/O: 0.
        """
        rng = random.Random(seed if seed is not None else self.seed)
        requests = []
        current_time = 0.0

        for i in range(n_requests):
            inter_arrival = rng.expovariate(arrival_rate)
            current_time += inter_arrival
            cpu_dur = rng.expovariate(mu_cpu)

            req = Request(
                id=i,
                arrival_time=current_time,
                req_type=RequestType.CPU_BOUND,
                cpu_pre=cpu_dur,
                io_delay=0.0,
                cpu_post=0.0
            )
            requests.append(req)

        return requests

    def generate_th3(
        self,
        n_requests: int,
        arrival_rate: float,
        p_io: float = 0.8,
        mu_io: float = 50.0,
        mu_cpu: float = 20.0,
        io_cpu_overhead: float = 0.0001,  # 0.1ms CPU dispatch/callback overhead
        seed: int = None
    ) -> List[Request]:
        """
        TH3: 80% I/O, 20% CPU tasks.
        Arrival: Poisson process with rate lambda (arrival_rate).
        80% tasks: I/O-bound with Exp(mu_io=50 req/s) + small CPU overhead.
        20% tasks: CPU-bound with Exp(mu_cpu=20 req/s).
        """
        rng = random.Random(seed if seed is not None else self.seed)
        requests = []
        current_time = 0.0

        for i in range(n_requests):
            inter_arrival = rng.expovariate(arrival_rate)
            current_time += inter_arrival

            is_io = rng.random() < p_io
            if is_io:
                io_dur = rng.expovariate(mu_io)
                req = Request(
                    id=i,
                    arrival_time=current_time,
                    req_type=RequestType.IO_BOUND,
                    cpu_pre=io_cpu_overhead / 2.0,
                    io_delay=io_dur,
                    cpu_post=io_cpu_overhead / 2.0
                )
            else:
                cpu_dur = rng.expovariate(mu_cpu)
                req = Request(
                    id=i,
                    arrival_time=current_time,
                    req_type=RequestType.CPU_BOUND,
                    cpu_pre=cpu_dur,
                    io_delay=0.0,
                    cpu_post=0.0
                )
            requests.append(req)

        return requests

    @staticmethod
    def clone_requests(requests: List[Request]) -> List[Request]:
        """Clone request objects to ensure identical workload input across comparative models."""
        cloned = []
        for r in requests:
            new_r = Request(
                id=r.id,
                arrival_time=r.arrival_time,
                req_type=r.req_type,
                cpu_pre=r.cpu_pre,
                io_delay=r.io_delay,
                cpu_post=r.cpu_post
            )
            cloned.append(new_r)
        return cloned
