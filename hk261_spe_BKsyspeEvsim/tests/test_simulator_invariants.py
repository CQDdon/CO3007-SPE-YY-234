"""Unit and invariant tests for the virtual-time asyncio DES engine and analytics."""

import math
import os
import sys
import unittest

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.dirname(CURRENT_DIR)
if PKG_DIR not in sys.path:
    sys.path.insert(0, PKG_DIR)

from spe_simulator.analytics.metrics import (
    MetricsCollector,
    erlang_c_theoretical,
    mm_inf_theoretical,
    nearest_rank_percentile,
)
from spe_simulator.engine import BunSimulator, LoomSimulator, NodeSimulator
from spe_simulator.models import Request, RequestType, SimEventType
from spe_simulator.workload import WorkloadGenerator


class TestSimulatorInvariants(unittest.TestCase):
    """Deterministic trace & boundary tests enforcing Examiner review invariants."""

    def test_bun_4xmm1_vs_loom_mm4_and_c1_parity(self):
        """
        Default Bun (c=4, 4x M/M/1 isolated queues) vs Loom (c=4, M/M/4 shared FIFO),
        and c=1 parity with Node.js.
        """
        self.assertEqual(NodeSimulator().cpu_slots, 1)
        self.assertEqual(BunSimulator().cpu_slots, 4)
        self.assertEqual(LoomSimulator().cpu_slots, 4)

        # 1. At c=1, Node, Bun, and Loom produce identical event traces
        c1_trace = [
            Request(id=0, arrival_time=0.0, req_type=RequestType.IO_BOUND,
                    cpu_pre=0.001, io_delay=0.05, cpu_post=0.001),
            Request(id=1, arrival_time=0.002, req_type=RequestType.CPU_BOUND,
                    cpu_pre=0.015),
        ]
        traces = []
        for sim in (
            NodeSimulator(cpu_slots=1, record_trace=True),
            BunSimulator(cpu_slots=1, record_trace=True),
            LoomSimulator(cpu_slots=1, record_trace=True),
        ):
            sim.add_workload(WorkloadGenerator.clone_workload(c1_trace))
            sim.run()
            traces.append(sim.event_trace)
        self.assertEqual(traces[0], traces[1])
        self.assertEqual(traces[0], traces[2])

        # 2. At c=4, Bun's isolated per-worker M/M/1 queue blocks id=4 behind id=0 on Worker 0
        #    even while Workers 1, 2, 3 are idle; Loom's M/M/4 dispatches id=4 immediately.
        hol_trace = [
            Request(id=0, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=1.0),
            Request(id=1, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=0.05),
            Request(id=2, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=0.05),
            Request(id=3, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=0.05),
            Request(id=4, arrival_time=0.1, req_type=RequestType.CPU_BOUND, cpu_pre=0.1),
        ]
        bun = BunSimulator(cpu_slots=4, routing_policy="round_robin")
        loom = LoomSimulator(cpu_slots=4)
        bun.add_workload(WorkloadGenerator.clone_workload(hol_trace))
        loom.add_workload(WorkloadGenerator.clone_workload(hol_trace))
        bun_done = {r.id: r for r in bun.run()}
        loom_done = {r.id: r for r in loom.run()}

        # id=4 lands on Worker 0 (4 % 4 == 0) in Bun -> waits 0.9s behind id=0 -> finishes at 1.1s
        self.assertAlmostEqual(bun_done[4].wait_cpu, 0.9, places=9)
        self.assertAlmostEqual(bun_done[4].finish_time, 1.1, places=9)
        # In Loom M/M/4, Workers 1..3 are idle at t=0.1 -> id=4 executes immediately (wait=0)
        self.assertAlmostEqual(loom_done[4].wait_cpu, 0.0, places=9)
        self.assertAlmostEqual(loom_done[4].finish_time, 0.2, places=9)

    def test_bun_4xmm1_queue_area_and_cutoff(self):
        """Per-worker M/M/1 queues accumulate busy/queue areas cleanly at cutoff."""
        trace = [
            Request(id=i, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=1.0)
            for i in range(6)
        ]
        bun = BunSimulator(cpu_slots=4, routing_policy="round_robin")
        bun.add_workload(trace)
        bun.run(until_time=0.5)
        self.assertEqual(bun.n_left, 6)
        # 4 workers busy for 0.5s = 2.0; 2 requests queued (on w=0, w=1) for 0.5s = 1.0
        self.assertAlmostEqual(bun.area_cpu_busy, 2.0, places=12)
        self.assertAlmostEqual(bun.area_cpu_queue, 1.0, places=12)

    def test_io_slots_bounded_fifo_queueing(self):
        """
        Examiner Repro #1: Two 1.0s I/O requests arriving at t=0.0 and t=0.1 with io_slots=1
        must queue in FIFO order rather than executing unconstrained.
        """
        reqs = [
            Request(id=0, arrival_time=0.0, req_type=RequestType.IO_BOUND, io_delay=1.0),
            Request(id=1, arrival_time=0.1, req_type=RequestType.IO_BOUND, io_delay=1.0),
        ]
        sim = NodeSimulator(cpu_slots=1, io_slots=1, record_trace=True)
        sim.add_workload(reqs)
        completed = sim.run()

        self.assertEqual([r.id for r in completed], [0, 1])
        self.assertAlmostEqual(completed[0].finish_time, 1.0, places=9)
        self.assertAlmostEqual(completed[0].wait_io, 0.0, places=9)
        self.assertAlmostEqual(completed[1].finish_time, 2.0, places=9)
        self.assertAlmostEqual(completed[1].wait_io, 0.9, places=9)
        self.assertAlmostEqual(sim.area_io_busy, 2.0, places=9)

        m = MetricsCollector.calculate_metrics(sim, arrival_rate=1.0)
        self.assertAlmostEqual(m["io_utilization"], 1.0, places=6)
        self.assertAlmostEqual(m["mean_wait_io_ms"], 450.0, places=3)
        self.assertEqual(sim.event_counts[SimEventType.IO_START.value], 2)
        self.assertEqual(sim.event_counts[SimEventType.IO_COMPLETE.value], 2)

    def test_until_time_horizon_integrals_and_n_left(self):
        """
        Examiner Repro #2: Two 10.0s CPU requests stopped at until_time=5.0 must advance
        simulation clock cleanly to 5.0s, accumulate full area, and count n_left=2.
        """
        reqs = [
            Request(id=0, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=10.0),
            Request(id=1, arrival_time=0.1, req_type=RequestType.CPU_BOUND, cpu_pre=10.0),
        ]
        sim = NodeSimulator(cpu_slots=1)
        sim.add_workload(reqs)
        completed = sim.run(until_time=5.0)

        self.assertEqual(len(completed), 0)
        self.assertEqual(sim.n_left, 2)
        self.assertAlmostEqual(sim.sim_end_time, 5.0, places=9)
        self.assertAlmostEqual(sim.area_cpu_busy, 5.0, places=9)
        self.assertAlmostEqual(sim.area_cpu_compute, 5.0, places=9)
        self.assertAlmostEqual(sim.area_cpu_queue, 4.9, places=9)
        self.assertAlmostEqual(sim.area_requests, 9.9, places=9)

        m = MetricsCollector.calculate_metrics(sim, arrival_rate=0.4)
        self.assertAlmostEqual(m["sim_time_s"], 5.0, places=6)
        self.assertAlmostEqual(m["cpu_utilization"], 1.0, places=6)
        self.assertEqual(m["n_left"], 2)
        self.assertEqual(m["total_completed"], 0)
        self.assertTrue(math.isnan(m["mean_response_time_ms"]))

    def test_appendix_a_yield_on_io_vs_blocking_hold_trace(self):
        """
        Examiner Appendix A Trace:
        Req A arrives t=0.0s: 1ms CPU_pre -> 50ms I/O -> 1ms CPU_post.
        Req B arrives t=0.002s: 10ms CPU_pre.
        Async (yield_on_io=True):  r_A = 52ms, r_B = 10ms.
        Blocking (yield_on_io=False): r_A = 52ms, r_B = 60ms (50ms wait while A holds worker).
        """
        trace = [
            Request(
                id=0,
                arrival_time=0.0,
                req_type=RequestType.IO_BOUND,
                cpu_pre=0.001,
                io_delay=0.050,
                cpu_post=0.001,
            ),
            Request(
                id=1,
                arrival_time=0.002,
                req_type=RequestType.CPU_BOUND,
                cpu_pre=0.010,
            ),
        ]

        # 1. Async non-blocking (yield CPU during I/O)
        sim_async = NodeSimulator(cpu_slots=1, yield_on_io=True, record_trace=True)
        sim_async.add_workload(WorkloadGenerator.clone_workload(trace))
        done_async = {r.id: r for r in sim_async.run()}
        self.assertAlmostEqual(done_async[0].response_time, 0.052, places=9)
        self.assertAlmostEqual(done_async[1].response_time, 0.010, places=9)
        self.assertAlmostEqual(done_async[1].wait_cpu, 0.0, places=9)

        # Verify monotonic non-decreasing timestamps in event trace
        timestamps = [t for t, _, _ in sim_async.event_trace]
        self.assertEqual(timestamps, sorted(timestamps))
        recorded_types = {ev for _, ev, _ in sim_async.event_trace}
        for req_ev in (
            SimEventType.ARRIVAL.value,
            SimEventType.CPU_START.value,
            SimEventType.CPU_COMPLETE.value,
            SimEventType.IO_START.value,
            SimEventType.IO_COMPLETE.value,
            SimEventType.REQUEST_FINISH.value,
        ):
            self.assertIn(req_ev, recorded_types)

        # 2. Blocking worker-hold (yield_on_io=False)
        sim_block = NodeSimulator(cpu_slots=1, yield_on_io=False, record_trace=True)
        sim_block.add_workload(WorkloadGenerator.clone_workload(trace))
        done_block = {r.id: r for r in sim_block.run()}
        self.assertAlmostEqual(done_block[0].response_time, 0.052, places=9)
        self.assertAlmostEqual(done_block[1].response_time, 0.060, places=9)
        self.assertAlmostEqual(done_block[1].wait_cpu, 0.050, places=9)
        # Worker pool occupied 0.062s, while actual CPU compute was only 0.012s
        self.assertAlmostEqual(sim_block.area_cpu_busy, 0.062, places=9)
        self.assertAlmostEqual(sim_block.area_cpu_compute, 0.012, places=9)

    def test_strict_fifo_and_identity_response_wait_service(self):
        """Queued requests execute strictly in FIFO arrival order and satisfy r = s + w."""
        reqs = [
            Request(id=0, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=1.0),
            Request(id=1, arrival_time=0.1, req_type=RequestType.CPU_BOUND, cpu_pre=0.5),
            Request(id=2, arrival_time=0.2, req_type=RequestType.CPU_BOUND, cpu_pre=0.5),
            Request(id=3, arrival_time=1.0, req_type=RequestType.CPU_BOUND, cpu_pre=0.5),
        ]
        sim = NodeSimulator(cpu_slots=1)
        sim.add_workload(reqs)
        done = sim.run()

        self.assertEqual([r.id for r in done], [0, 1, 2, 3])
        self.assertAlmostEqual(done[0].finish_time, 1.0, places=9)
        self.assertAlmostEqual(done[1].finish_time, 1.5, places=9)
        self.assertAlmostEqual(done[2].finish_time, 2.0, places=9)
        self.assertAlmostEqual(done[3].finish_time, 2.5, places=9)
        for r in done:
            self.assertAlmostEqual(
                r.response_time - r.service_time, r.wait_cpu + r.wait_io, places=12
            )

    def test_warmup_reset_synchronizes_measurement_window(self):
        """WARMUP_END resets integral accumulators cleanly without leaking warm-up activity."""
        reqs = [
            # Warm-up window [0, 2.0): 1 request finishes at t=1.0
            Request(id=0, arrival_time=0.0, req_type=RequestType.CPU_BOUND, cpu_pre=1.0),
            # Measurement window [2.0, 6.0]: finishes at t=4.0 inside window
            Request(id=1, arrival_time=2.5, req_type=RequestType.CPU_BOUND, cpu_pre=1.5),
        ]
        sim = NodeSimulator(cpu_slots=1, warmup_time=2.0)
        sim.add_workload(reqs)
        sim.run(until_time=6.0)

        self.assertEqual(sim.event_counts[SimEventType.WARMUP_END.value], 1)
        self.assertAlmostEqual(sim.window_start_time, 2.0, places=9)
        self.assertAlmostEqual(sim.sim_end_time, 6.0, places=9)
        self.assertEqual(sim.window_arrivals, 1)
        self.assertEqual(sim.window_completions, 1)
        # Only Req 1's 1.5s compute lies in [2.0, 6.0] (Req 0 ran in [0.0, 1.0])
        self.assertAlmostEqual(sim.area_cpu_busy, 1.5, places=9)

        m = MetricsCollector.calculate_metrics(sim, arrival_rate=0.25)
        self.assertAlmostEqual(m["sim_time_s"], 4.0, places=6)
        self.assertAlmostEqual(m["cpu_utilization"], 1.5 / 4.0, places=6)

    def test_seed_derivation_crn_and_analytics_formulas(self):
        """Independent derived seeds across rates, exact Erlang-C table, and nearest-rank percentiles."""
        s10 = WorkloadGenerator.derive_seed(42, "TH1", 10)
        s25 = WorkloadGenerator.derive_seed(42, "TH1", 25)
        self.assertNotEqual(s10, s25)

        w10 = WorkloadGenerator(seed=s10).generate_th1(10.0, num_requests=20)
        w25 = WorkloadGenerator(seed=s25).generate_th1(25.0, num_requests=20)
        self.assertNotEqual([round(r.io_delay, 9) for r in w10], [round(r.io_delay, 9) for r in w25])

        # Exact Erlang-C verification against Examiner table (mu = 20 req/s)
        m1 = erlang_c_theoretical(c=1, lam=10.0, mu=20.0)
        self.assertAlmostEqual(m1["e_w_ms"], 50.0, places=3)
        self.assertAlmostEqual(m1["e_r_ms"], 100.0, places=3)

        m4 = erlang_c_theoretical(c=4, lam=40.0, mu=20.0)
        self.assertAlmostEqual(m4["e_w_ms"], 4.3478, places=3)
        self.assertAlmostEqual(m4["e_r_ms"], 54.3478, places=3)

        m8 = erlang_c_theoretical(c=8, lam=100.0, mu=20.0)
        self.assertAlmostEqual(m8["e_w_ms"], 2.7878, places=3)
        self.assertAlmostEqual(m8["e_r_ms"], 52.7878, places=3)

        minf = mm_inf_theoretical(lam=40.0, mu=50.0)
        self.assertAlmostEqual(minf["e_r_ms"], 20.0, places=6)
        self.assertAlmostEqual(minf["e_n"], 0.8, places=6)

        vals = [float(i) for i in range(1, 101)]
        self.assertEqual(nearest_rank_percentile(vals, 95.0), 95.0)
        self.assertEqual(nearest_rank_percentile(vals, 99.0), 99.0)


if __name__ == "__main__":
    unittest.main()
