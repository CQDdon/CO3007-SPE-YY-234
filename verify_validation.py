#!/usr/bin/env python3
"""
Rigorous Verification & Validation (V&V) suite for CO3007 Discrete-Event Simulator.

Architecture evaluated:
  - Node.js (c=1): 1 x M/M/1 event loop
  - Bun (c=4):     4 x M/M/1 parallel isolated worker queues (rate lambda/4 each)
  - Java Loom (c=4): M/M/4 shared global FIFO carrier pool
  (c=8 configuration removed per team specification.)
"""

from __future__ import annotations

import csv
import math
import os
import sys
import unittest
from typing import Any, Dict, List

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.join(CURRENT_DIR, "hk261_spe_BKsyspeEvsim")
if SIM_DIR not in sys.path:
    sys.path.insert(0, SIM_DIR)

from spe_simulator.analytics.metrics import (
    MetricsCollector,
    erlang_c_theoretical,
    mm_inf_theoretical,
)
from spe_simulator.engine import BunSimulator, LoomSimulator, NodeSimulator
from spe_simulator.workload import WorkloadGenerator
from tests.test_queues import TestQueues
from tests.test_simulator_invariants import TestSimulatorInvariants


WARMUP_S = 20.0
UNTIL_S = 120.0  # T_meas = 100s per seed
VAL_SEEDS = [42, 43, 44, 45, 46]


def _run_pooled_th(
    sim_cls,
    sim_kwargs: Dict[str, Any],
    gen_fn_name: str,
    lam: float,
    tag: str,
    seeds: List[int] = VAL_SEEDS,
) -> Dict[str, float]:
    """Run multi-seed simulations and pool metrics cleanly for tight analytical checks."""
    rows = []
    for seed in seeds:
        dseed = WorkloadGenerator.derive_seed(seed, tag, lam)
        wg = WorkloadGenerator(seed=dseed)
        workload = getattr(wg, gen_fn_name)(arrival_rate=lam, until_time=UNTIL_S)
        kw = dict(sim_kwargs)
        if sim_cls is BunSimulator and "routing_seed" not in kw:
            kw["routing_seed"] = WorkloadGenerator.derive_seed(seed, f"BUN_ROUTE_{tag}", lam)
        sim = sim_cls(**kw, warmup_time=WARMUP_S)
        sim.add_workload(workload)
        sim.run(until_time=UNTIL_S)
        rows.append(MetricsCollector.calculate_metrics(sim, arrival_rate=lam))

    keys = [
        "throughput_rps",
        "cpu_utilization",
        "core_utilization",
        "io_utilization",
        "mean_response_time_ms",
        "mean_waiting_time_ms",
        "e_n_measured",
        "e_n_little",
        "little_law_rel_error_pct",
        "n_left",
    ]
    out = {}
    for k in keys:
        vals = [r[k] for r in rows if not math.isnan(r[k])]
        out[k] = sum(vals) / len(vals) if vals else float("nan")
    return out


def verify_gate1_unit_invariants() -> bool:
    print("\n" + "=" * 72)
    print("GATE 1: UNIT TESTS, EXAMINER REPROS & 4xM/M/1 vs M/M/4 INVARIANTS")
    print("=" * 72)
    suite = unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestQueues))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestSimulatorInvariants))
    runner = unittest.TextTestRunner(verbosity=2)
    res = runner.run(suite)
    return res.wasSuccessful()


def verify_gate2_analytical_convergence() -> bool:
    print("\n" + "=" * 72)
    print("GATE 2: ANALYTICAL QUEUE CONVERGENCE (M/M/inf, Node M/M/1, Bun 4xM/M/1, Loom M/M/4)")
    print("=" * 72)
    all_ok = True

    # 2a. TH1 M/M/inf (io_slots=1000, mu_io=50)
    print("\n[2a] TH1 Pure I/O M/M/inf (io_slots=1000, exact E[r]=20.0ms, E[w]=0.0ms):")
    for lam in [10.0, 25.0, 40.0]:
        sim_m = _run_pooled_th(NodeSimulator, {"cpu_slots": 1, "io_slots": 1000}, "generate_th1", lam, "TH1")
        th = mm_inf_theoretical(lam=lam, mu=50.0)
        err_er = abs(sim_m["mean_response_time_ms"] - th["e_r_ms"]) / th["e_r_ms"] * 100.0
        ok = err_er < 5.0 and sim_m["mean_waiting_time_ms"] < 0.05
        all_ok = all_ok and ok
        print(
            f"  λ={lam:>4.0f}: Sim E[r]={sim_m['mean_response_time_ms']:.3f}ms vs Exact={th['e_r_ms']:.3f}ms "
            f"(err={err_er:.2f}%), E[w]={sim_m['mean_waiting_time_ms']:.4f}ms | {'PASS' if ok else 'FAIL'}"
        )

    # 2b. TH1b Bounded I/O M/M/1 (io_slots=1, mu_io=50) pooled over 10 seeds
    th1b_seeds = list(range(42, 52))
    print("\n[2b] TH1b Bounded I/O M/M/1 (io_slots=1, 10 seeds pooled, exact Erlang-C E[r] & E[w]):")
    for lam in [10.0, 25.0, 40.0]:
        sim_m = _run_pooled_th(
            NodeSimulator, {"cpu_slots": 1, "io_slots": 1}, "generate_th1", lam, "TH1", seeds=th1b_seeds
        )
        th = erlang_c_theoretical(c=1, lam=lam, mu=50.0)
        err_er = abs(sim_m["mean_response_time_ms"] - th["e_r_ms"]) / th["e_r_ms"] * 100.0
        err_u = abs(sim_m["io_utilization"] - th["utilization"]) * 100.0
        tol = 8.0 if th["rho"] >= 0.75 else 5.0
        ok = err_er < tol and err_u < 3.0
        all_ok = all_ok and ok
        print(
            f"  λ={lam:>4.0f} (ρ={th['rho']:.2f}): Sim E[r]={sim_m['mean_response_time_ms']:.2f}ms vs "
            f"M/M/1={th['e_r_ms']:.2f}ms (err={err_er:.2f}%), Sim E[w]={sim_m['mean_waiting_time_ms']:.2f}ms "
            f"vs {th['e_w_ms']:.2f}ms, U_IO={sim_m['io_utilization']:.3f} | {'PASS' if ok else 'FAIL'}"
        )

    # 2c. TH2 Node (1xM/M/1), Bun (4xM/M/1 at rate lam/4), Loom (1xM/M/4), 15 seeds pooled
    th2c_seeds = list(range(42, 57))
    print("\n[2c] TH2 Pure CPU (15 seeds pooled, mu_cpu=20): Node M/M/1, Bun 4xM/M/1 (λ/4), Loom M/M/4:")
    cases = [
        # (cls, kwargs, model_label, effective_c, effective_lam)
        (NodeSimulator, {"cpu_slots": 1}, "Node M/M/1", 1, 10.0, 10.0),
        (BunSimulator, {"cpu_slots": 4}, "Bun 4xM/M/1", 1, 10.0, 2.5),
        (BunSimulator, {"cpu_slots": 4}, "Bun 4xM/M/1", 1, 20.0, 5.0),
        (BunSimulator, {"cpu_slots": 4}, "Bun 4xM/M/1", 1, 40.0, 10.0),
        (BunSimulator, {"cpu_slots": 4}, "Bun 4xM/M/1", 1, 60.0, 15.0),
        (LoomSimulator, {"cpu_slots": 4}, "Loom M/M/4", 4, 10.0, 10.0),
        (LoomSimulator, {"cpu_slots": 4}, "Loom M/M/4", 4, 20.0, 20.0),
        (LoomSimulator, {"cpu_slots": 4}, "Loom M/M/4", 4, 40.0, 40.0),
        (LoomSimulator, {"cpu_slots": 4}, "Loom M/M/4", 4, 60.0, 60.0),
    ]
    for cls, kw, label, eff_c, lam, eff_lam in cases:
        sim_m = _run_pooled_th(cls, kw, "generate_th2", lam, "TH2", seeds=th2c_seeds)
        th = erlang_c_theoretical(c=eff_c, lam=eff_lam, mu=20.0)
        err_er = abs(sim_m["mean_response_time_ms"] - th["e_r_ms"]) / th["e_r_ms"] * 100.0
        err_u = abs(sim_m["cpu_utilization"] - th["utilization"]) * 100.0
        tol = 8.0 if th["rho"] >= 0.70 else 5.0
        ok = err_er < tol and err_u < 3.0
        all_ok = all_ok and ok
        print(
            f"  {label:<11} λ={lam:>2.0f} (ρ={th['rho']:.3f}): Sim E[r]={sim_m['mean_response_time_ms']:>6.2f}ms "
            f"vs Exact={th['e_r_ms']:>6.2f}ms (err={err_er:.2f}%), Sim E[w]={sim_m['mean_waiting_time_ms']:>6.2f}ms "
            f"vs {th['e_w_ms']:>6.2f}ms | {'PASS' if ok else 'FAIL'}"
        )

    return all_ok


def verify_gate3_littles_law_and_overload() -> bool:
    print("\n" + "=" * 72)
    print("GATE 3: LITTLE'S LAW (rho < 1) & OVERLOAD INVARIANTS (rho >= 1)")
    print("=" * 72)
    all_ok = True

    print("\n[3a] Stable Steady-State Regimes (rho < 1 => |E[n]_meas - X*E[r]| < 5%):")
    stable_checks = [
        ("TH1", BunSimulator, {"cpu_slots": 4, "io_slots": 1000}, "generate_th1", 40.0),
        ("TH2", NodeSimulator, {"cpu_slots": 1}, "generate_th2", 10.0),
        ("TH2", BunSimulator, {"cpu_slots": 4}, "generate_th2", 40.0),
        ("TH2", BunSimulator, {"cpu_slots": 4}, "generate_th2", 60.0),
        ("TH2", LoomSimulator, {"cpu_slots": 4}, "generate_th2", 40.0),
        ("TH2", LoomSimulator, {"cpu_slots": 4}, "generate_th2", 60.0),
        ("TH3", NodeSimulator, {"cpu_slots": 1, "yield_on_io": True}, "generate_th3", 40.0),
        ("TH3", BunSimulator, {"cpu_slots": 4, "yield_on_io": True}, "generate_th3", 90.0),
        ("TH3", LoomSimulator, {"cpu_slots": 4, "yield_on_io": True}, "generate_th3", 90.0),
    ]
    for tag, cls, kw, gen_fn, lam in stable_checks:
        m = _run_pooled_th(cls, kw, gen_fn, lam, tag)
        rel_err = abs(m["e_n_measured"] - m["e_n_little"]) / m["e_n_measured"] * 100.0
        ok = rel_err < 5.0
        all_ok = all_ok and ok
        print(
            f"  {tag} {cls.__name__:<13} c={kw['cpu_slots']} λ={lam:>3.0f}: E[n]_meas={m['e_n_measured']:.3f} vs "
            f"X*E[r]={m['e_n_little']:.3f} (err={rel_err:.2f}%) | {'PASS' if ok else 'FAIL'}"
        )

    print("\n[3b] Saturated Overload Regimes (rho > 1 => exclude steady Little's Law; check cap & N_left > 0):")
    overload_checks = [
        ("TH2", NodeSimulator, {"cpu_slots": 1}, "generate_th2", 40.0, 20.0),
        ("TH2", BunSimulator, {"cpu_slots": 4}, "generate_th2", 100.0, 80.0),
        ("TH2", LoomSimulator, {"cpu_slots": 4}, "generate_th2", 100.0, 80.0),
        ("TH3", NodeSimulator, {"cpu_slots": 1, "yield_on_io": True}, "generate_th3", 90.0, 86.21),
    ]
    for tag, cls, kw, gen_fn, lam, cap_rps in overload_checks:
        m = _run_pooled_th(cls, kw, gen_fn, lam, tag)
        ok = m["cpu_utilization"] >= 0.94 and m["n_left"] > 10.0 and m["throughput_rps"] <= cap_rps * 1.08
        all_ok = all_ok and ok
        print(
            f"  {tag} {cls.__name__:<13} c={kw['cpu_slots']} yield={kw.get('yield_on_io', True)} λ={lam:>3.0f}: "
            f"X={m['throughput_rps']:.2f}<={cap_rps:.1f}, U={m['cpu_utilization']:.3f}, "
            f"N_left={m['n_left']:.1f} | {'PASS' if ok else 'FAIL'}"
        )

    return all_ok


def verify_gate4_causal_matrix() -> bool:
    print("\n" + "=" * 72)
    print("GATE 4: NON-BLOCKING PARITY (c=1) & POOLING DOMINANCE (M/M/4 vs 4xM/M/1)")
    print("=" * 72)
    lam = 70.0
    seed = WorkloadGenerator.derive_seed(42, "TH3_CAUSAL", lam)
    workload = WorkloadGenerator(seed=seed).generate_th3(arrival_rate=lam, until_time=UNTIL_S)

    configs = [
        ("Node (c=1, async)", NodeSimulator(cpu_slots=1, yield_on_io=True, warmup_time=WARMUP_S)),
        ("Bun (c=1, async)", BunSimulator(cpu_slots=1, yield_on_io=True, warmup_time=WARMUP_S)),
        ("Loom (c=1, async)", LoomSimulator(cpu_slots=1, yield_on_io=True, warmup_time=WARMUP_S)),
        ("Loom (c=4, M/M/4)", LoomSimulator(cpu_slots=4, yield_on_io=True, warmup_time=WARMUP_S)),
    ]
    res = {}
    for label, sim in configs:
        sim.add_workload(WorkloadGenerator.clone_workload(workload))
        sim.run(until_time=UNTIL_S)
        res[label] = MetricsCollector.calculate_metrics(sim, arrival_rate=lam)

    # Parity check at c=1
    n_er = res["Node (c=1, async)"]["mean_response_time_ms"]
    b1_er = res["Bun (c=1, async)"]["mean_response_time_ms"]
    l1_er = res["Loom (c=1, async)"]["mean_response_time_ms"]
    parity_ok = abs(n_er - b1_er) < 1e-9 and abs(n_er - l1_er) < 1e-9

    # Worker scaling c=1 -> c=4 (non-blocking)
    c4 = res["Loom (c=4, M/M/4)"]
    scaling_ok = c4["mean_response_time_ms"] < n_er

    # Pooling dominance on TH2 at c=4, lambda=60 (Loom M/M/4 vs Bun 4xM/M/1)
    bun_th2 = _run_pooled_th(BunSimulator, {"cpu_slots": 4}, "generate_th2", 60.0, "TH2")
    loom_th2 = _run_pooled_th(LoomSimulator, {"cpu_slots": 4}, "generate_th2", 60.0, "TH2")
    pooling_ok = (
        loom_th2["mean_response_time_ms"] < bun_th2["mean_response_time_ms"]
        and loom_th2["mean_waiting_time_ms"] < bun_th2["mean_waiting_time_ms"]
    )

    print(f"  Parity (c=1 async): Node={n_er:.4f}ms, Bun={b1_er:.4f}ms, Loom={l1_er:.4f}ms -> {'PASS' if parity_ok else 'FAIL'}")
    print(f"  Scaling (c=1 vs c=4 @ TH3 λ=70): c=1 E[r]={n_er:.2f}ms -> c=4 E[r]={c4['mean_response_time_ms']:.2f}ms -> {'PASS' if scaling_ok else 'FAIL'}")
    print(
        f"  Pooling (M/M/4 vs 4xM/M/1 @ c=4, TH2 λ=60): Loom M/M/4 E[r]={loom_th2['mean_response_time_ms']:.2f}ms "
        f"(E[w]={loom_th2['mean_waiting_time_ms']:.2f}ms) < Bun 4xM/M/1 E[r]={bun_th2['mean_response_time_ms']:.2f}ms "
        f"(E[w]={bun_th2['mean_waiting_time_ms']:.2f}ms) -> {'PASS' if pooling_ok else 'FAIL'}"
    )
    return parity_ok and scaling_ok and pooling_ok


def verify_gate5_csv_outputs() -> bool:
    print("\n" + "=" * 72)
    print("GATE 5: OUTPUT CSV ARTIFACTS & SCHEMA INTEGRITY CHECK (NON-BLOCKING, NO c=8)")
    print("=" * 72)
    out_dir = os.path.join(CURRENT_DIR, "output")
    expected_csvs = [
        "result_th1.csv",
        "result_th1_bounded_io.csv",
        "result_th2.csv",
        "result_th3.csv",
        "result_bun_4xmm1_vs_loom_mm4.csv",
    ]
    expected_figs = [
        "figure_5_2_a_th1_io.png",
        "figure_5_2_b_th2_cpu.png",
        "figure_5_2_c_th3_mixed.png",
    ]
    required_cols = {
        "model",
        "cpu_slots",
        "io_slots",
        "yield_on_io",
        "lambda_rps",
        "sim_time_s",
        "n_left",
        "throughput_rps",
        "cpu_utilization",
        "io_utilization",
        "mean_response_time_ms",
        "p95_response_time_ms",
        "p99_response_time_ms",
        "mean_wait_cpu_ms",
        "mean_wait_io_ms",
        "e_n_measured",
        "e_n_little",
    }
    all_ok = True
    for fname in expected_csvs:
        path = os.path.join(out_dir, fname)
        if not os.path.exists(path):
            print(f"  MISSING CSV: {fname} -> FAIL")
            all_ok = False
            continue
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            cols = set(reader.fieldnames or [])
            rows = list(reader)
        if fname == "result_bun_4xmm1_vs_loom_mm4.csv":
            ok = len(rows) > 0 and "delta_mean_response_time_ms" in cols
            print(f"  {fname:<33}: {len(rows):>2} rows, paired delta OK={ok} -> {'PASS' if ok else 'FAIL'}")
            all_ok = all_ok and ok
            continue
        missing = required_cols - cols
        no_c8 = all(r.get("cpu_slots") != "8" and "c=8" not in r.get("model", "") for r in rows)
        bun_c4 = all(r.get("cpu_slots") == "4" for r in rows if "Bun" in r.get("model", ""))
        ok = len(rows) > 0 and not missing and no_c8 and bun_c4
        all_ok = all_ok and ok
        print(
            f"  {fname:<33}: {len(rows):>2} rows, cols OK={not missing}, no c=8={no_c8}, Bun c=4={bun_c4} -> "
            f"{'PASS' if ok else 'FAIL'}"
        )

    for fname in expected_figs:
        path = os.path.join(out_dir, fname)
        ok = os.path.exists(path) and os.path.getsize(path) > 10_000
        all_ok = all_ok and ok
        sz = os.path.getsize(path) // 1024 if os.path.exists(path) else 0
        print(f"  {fname:<33}: {sz:>4} KB -> {'PASS' if ok else 'FAIL'}")

    return all_ok


def main() -> int:
    g1 = verify_gate1_unit_invariants()
    g2 = verify_gate2_analytical_convergence()
    g3 = verify_gate3_littles_law_and_overload()
    g4 = verify_gate4_causal_matrix()
    g5 = verify_gate5_csv_outputs()

    print("\n" + "=" * 72)
    print("FINAL VALIDATION SUMMARY")
    print("=" * 72)
    for name, flag in [
        ("Gate 1 (Unit, Repro & 4xM/M/1 Invariants)", g1),
        ("Gate 2 (Exact M/M/1, 4xM/M/1, M/M/4 Convergence)", g2),
        ("Gate 3 (Little's Law & Overload Regimes)", g3),
        ("Gate 4 (Causal Isolation & M/M/4 Dominance)", g4),
        ("Gate 5 (CSV & Figure Deliverables, No c=8)", g5),
    ]:
        print(f"  {name:<50}: {'PASS' if flag else 'FAIL'}")

    return 0 if (g1 and g2 and g3 and g4 and g5) else 1


if __name__ == "__main__":
    sys.exit(main())
