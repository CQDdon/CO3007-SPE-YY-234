"""Main experiment runner for CO3007 SPE simulations (TH1, TH2, TH3)."""

from __future__ import annotations

import math
import os
import sys
from typing import Any, Callable, Dict, List, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from spe_simulator.analytics.metrics import MetricsCollector, erlang_c_theoretical
from spe_simulator.engine import BunSimulator, LoomSimulator, NodeSimulator
from spe_simulator.models.request import Request
from spe_simulator.workload import WorkloadGenerator


# Fixed measurement window configuration across all scenarios and load levels
WARMUP_TIME_S = 20.0
UNTIL_TIME_S = 120.0  # Measurement window T_meas = 100.0s per seed (500s pooled across 5 seeds)
SEEDS = [42, 43, 44, 45, 46]

NUMERIC_AGG_FIELDS = [
    "sim_time_s",
    "total_arrivals",
    "total_completed",
    "n_left",
    "throughput_rps",
    "arrival_rate_measured_rps",
    "cpu_utilization",
    "core_utilization",
    "io_utilization",
    "mean_response_time_ms",
    "p95_response_time_ms",
    "p99_response_time_ms",
    "io_req_mean_ms",
    "io_req_p95_ms",
    "io_req_p99_ms",
    "cpu_req_mean_ms",
    "cpu_req_p95_ms",
    "cpu_req_p99_ms",
    "mean_waiting_time_ms",
    "mean_wait_cpu_ms",
    "mean_wait_io_ms",
    "avg_cpu_queue_len",
    "avg_io_queue_len",
    "e_n_measured",
    "e_n_little",
    "e_n_little_theoretical",
    "little_law_rel_error_pct",
]


def _run_model_on_trace(
    sim_factory: Callable[[], Any],
    base_workload: List[Request],
    lam: float,
    seed: int,
    scenario: str,
) -> Dict[str, Any]:
    sim = sim_factory()
    sim.add_workload(WorkloadGenerator.clone_workload(base_workload))
    sim.run(until_time=UNTIL_TIME_S)
    m = MetricsCollector.calculate_metrics(sim, arrival_rate=lam)
    m["scenario"] = scenario
    m["seed"] = seed
    return m


def _print_row_summary(rows: List[Dict[str, Any]], title: str) -> None:
    print(f"\n--- {title} ---")
    for r in rows:
        er = r["mean_response_time_ms"]
        p99 = r["p99_response_time_ms"]
        er_s = f"{er:.2f}±{r.get('mean_response_time_ms_ci95', 0):.2f}ms" if not math.isnan(er) else "N/A"
        p99_s = f"{p99:.2f}ms" if not math.isnan(p99) else "N/A"
        print(
            f"  λ={r['lambda_rps']:>3} | {r['model']:<26} | X={r['throughput_rps']:>6.2f} rps | "
            f"U_cpu={r['cpu_utilization']:.3f} | U_io={r['io_utilization']:.4f} | "
            f"E[r]={er_s:<18} | P99={p99_s:<8} | N_left={r['n_left']:.1f}"
        )


def _paired_bun_loom(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compare c=4 models within each scenario, arrival rate, and seed."""
    by_trace: Dict[tuple, Dict[str, Dict[str, Any]]] = {}
    for row in rows:
        key = (row["scenario"], row["lambda_rps"], row["seed"])
        by_trace.setdefault(key, {})[row["model"]] = row

    paired = []
    for (scenario, lam, seed), models in by_trace.items():
        bun = models["Bun (c=4)"]
        loom = models["Java Loom (c=4)"]
        if bun["total_arrivals"] != loom["total_arrivals"]:
            raise AssertionError(f"Different arrivals in paired trace {scenario}, {lam}, {seed}")
        delta = {"scenario": scenario, "lambda_rps": lam, "seed": seed}
        for field in ("mean_response_time_ms", "p99_response_time_ms",
                      "mean_wait_cpu_ms", "throughput_rps", "n_left"):
            delta[f"delta_{field}"] = bun[field] - loom[field]
            if delta[f"delta_{field}"] != 0.0:
                raise AssertionError(
                    f"Matched Bun/Loom workflows diverged: {scenario}, λ={lam}, "
                    f"seed={seed}, {field}"
                )
        paired.append(delta)
    return paired


def run_experiments(output_dir: str = "output", seeds: Sequence[int] = SEEDS) -> None:
    os.makedirs(output_dir, exist_ok=True)
    print(
        f"Running Virtual-Time Asyncio DES | Window: [{WARMUP_TIME_S:.0f}s, {UNTIL_TIME_S:.0f}s] "
        f"(T_meas={UNTIL_TIME_S - WARMUP_TIME_S:.0f}s) | Seeds: {list(seeds)}"
    )

    # =========================================================================
    # TH1: 100% I/O-bound (M/M/inf regime with io_slots=1000 + bounded c_IO=1)
    # =========================================================================
    print("\n=== TH1: 100% I/O-bound (E[S_IO] = 20 ms, c_IO = 1000) ===")
    th1_lambdas = [10, 25, 40]
    th1_raw: List[Dict[str, Any]] = []
    th1_bounded_raw: List[Dict[str, Any]] = []

    for lam in th1_lambdas:
        for seed in seeds:
            derived = WorkloadGenerator.derive_seed(seed, "TH1", lam)
            workload = WorkloadGenerator(seed=derived).generate_th1(
                arrival_rate=float(lam), until_time=UNTIL_TIME_S
            )
            models = [
                lambda: NodeSimulator(cpu_slots=1, io_slots=1000, warmup_time=WARMUP_TIME_S),
                lambda: BunSimulator(cpu_slots=4, io_slots=1000, warmup_time=WARMUP_TIME_S),
                lambda: LoomSimulator(name="Java Loom (c=4)", cpu_slots=4, io_slots=1000,
                                      warmup_time=WARMUP_TIME_S),
                lambda: LoomSimulator(cpu_slots=8, io_slots=1000, warmup_time=WARMUP_TIME_S),
            ]
            for fac in models:
                th1_raw.append(_run_model_on_trace(fac, workload, float(lam), seed, "TH1"))

            # Explicit bounded c_IO=1 verification sub-experiment (exact M/M/1 behavior)
            th1_bounded_raw.append(
                _run_model_on_trace(
                    lambda: NodeSimulator(
                        name="Bounded I/O (c_IO=1)",
                        cpu_slots=1,
                        io_slots=1,
                        warmup_time=WARMUP_TIME_S,
                    ),
                    workload,
                    float(lam),
                    seed,
                    "TH1_BOUNDED_IO",
                )
            )

    th1_agg = MetricsCollector.aggregate_seed_metrics(
        th1_raw, ["scenario", "model", "cpu_slots", "io_slots", "yield_on_io", "lambda_rps"], NUMERIC_AGG_FIELDS
    )
    th1_bounded_agg = MetricsCollector.aggregate_seed_metrics(
        th1_bounded_raw,
        ["scenario", "model", "cpu_slots", "io_slots", "yield_on_io", "lambda_rps"],
        NUMERIC_AGG_FIELDS,
    )
    MetricsCollector.save_to_csv(th1_agg, os.path.join(output_dir, "result_th1.csv"))
    MetricsCollector.save_to_csv(th1_bounded_agg, os.path.join(output_dir, "result_th1_bounded_io.csv"))
    _print_row_summary(th1_agg, "TH1 Aggregated (Unbounded c_IO=1000)")
    _print_row_summary(th1_bounded_agg, "TH1b Aggregated (Bounded c_IO=1 => M/M/1)")

    # =========================================================================
    # TH2: 100% CPU-bound (E[S_CPU] = 50 ms, c in {1, 4, 8})
    # =========================================================================
    print("\n=== TH2: 100% CPU-bound (E[S_CPU] = 50 ms, matched c=4 workflows) ===")
    th2_lambdas = [10, 20, 40, 80, 100, 140]
    th2_raw: List[Dict[str, Any]] = []

    for lam in th2_lambdas:
        for seed in seeds:
            derived = WorkloadGenerator.derive_seed(seed, "TH2", lam)
            workload = WorkloadGenerator(seed=derived).generate_th2(
                arrival_rate=float(lam), until_time=UNTIL_TIME_S
            )
            models = [
                lambda: NodeSimulator(cpu_slots=1, warmup_time=WARMUP_TIME_S),
                lambda: BunSimulator(cpu_slots=4, warmup_time=WARMUP_TIME_S),
                lambda: LoomSimulator(name="Java Loom (c=4)", cpu_slots=4, warmup_time=WARMUP_TIME_S),
                lambda: LoomSimulator(name="Java Loom (c=8)", cpu_slots=8, warmup_time=WARMUP_TIME_S),
            ]
            for fac in models:
                th2_raw.append(_run_model_on_trace(fac, workload, float(lam), seed, "TH2"))

    th2_agg = MetricsCollector.aggregate_seed_metrics(
        th2_raw, ["scenario", "model", "cpu_slots", "io_slots", "yield_on_io", "lambda_rps"], NUMERIC_AGG_FIELDS
    )
    MetricsCollector.save_to_csv(th2_agg, os.path.join(output_dir, "result_th2.csv"))
    _print_row_summary(th2_agg, "TH2 Aggregated (CPU-bound)")

    # =========================================================================
    # TH3: Mixed Workload (80% I/O + 20% CPU) + policy sensitivity runs
    # =========================================================================
    print("\n=== TH3: Mixed (80% I/O + 20% CPU) & Policy Sensitivity ===")
    th3_lambdas = [10, 25, 40, 70, 90]
    th3_raw: List[Dict[str, Any]] = []
    factor_raw: List[Dict[str, Any]] = []

    for lam in th3_lambdas:
        for seed in seeds:
            derived = WorkloadGenerator.derive_seed(seed, "TH3", lam)
            workload = WorkloadGenerator(seed=derived).generate_th3(
                arrival_rate=float(lam), until_time=UNTIL_TIME_S
            )
            main_models = [
                lambda: NodeSimulator(cpu_slots=1, yield_on_io=True, warmup_time=WARMUP_TIME_S),
                lambda: BunSimulator(cpu_slots=4, yield_on_io=True, warmup_time=WARMUP_TIME_S),
                lambda: LoomSimulator(
                    name="Java Loom (c=4)", cpu_slots=4, yield_on_io=True, warmup_time=WARMUP_TIME_S
                ),
                lambda: LoomSimulator(
                    name="Java Loom (c=8)", cpu_slots=8, yield_on_io=True, warmup_time=WARMUP_TIME_S
                ),
            ]
            seed_th3 = {}
            for fac in main_models:
                row = _run_model_on_trace(fac, workload, float(lam), seed, "TH3")
                th3_raw.append(row)
                seed_th3[row["model"]] = row

            # Reuse TH3 runs for yield/capacity comparisons and Bun/Loom parity.
            reuse_map = [
                ("Node.js (c=1)", "Async c=1 (Node/Fair)"),
                ("Bun (c=4)", "Async c=4 (Bun Workers)"),
                ("Java Loom (c=4)", "Async c=4 (Loom carriers)"),
                ("Java Loom (c=8)", "Async c=8 (Loom)"),
            ]
            for src_name, factor_name in reuse_map:
                copied = dict(seed_th3[src_name])
                copied["model"] = factor_name
                copied["scenario"] = "TH3_FACTOR"
                factor_raw.append(copied)

            extra_factor_models = [
                lambda: BunSimulator(
                    name="Bun Parity c=1 (Async)", cpu_slots=1, yield_on_io=True, warmup_time=WARMUP_TIME_S
                ),
                lambda: NodeSimulator(
                    name="Blocking c=1 (Hold I/O)", cpu_slots=1, yield_on_io=False, warmup_time=WARMUP_TIME_S
                ),
                lambda: LoomSimulator(
                    name="Blocking c=4 (Hold I/O)", cpu_slots=4, yield_on_io=False, warmup_time=WARMUP_TIME_S
                ),
            ]
            for fac in extra_factor_models:
                factor_raw.append(_run_model_on_trace(fac, workload, float(lam), seed, "TH3_FACTOR"))

    th3_agg = MetricsCollector.aggregate_seed_metrics(
        th3_raw, ["scenario", "model", "cpu_slots", "io_slots", "yield_on_io", "lambda_rps"], NUMERIC_AGG_FIELDS
    )
    factor_agg = MetricsCollector.aggregate_seed_metrics(
        factor_raw, ["scenario", "model", "cpu_slots", "io_slots", "yield_on_io", "lambda_rps"], NUMERIC_AGG_FIELDS
    )
    MetricsCollector.save_to_csv(th3_agg, os.path.join(output_dir, "result_th3.csv"))
    MetricsCollector.save_to_csv(factor_agg, os.path.join(output_dir, "result_factor_isolation.csv"))
    paired_raw = _paired_bun_loom(th1_raw + th2_raw + th3_raw)
    paired_fields = [key for key in paired_raw[0] if key.startswith("delta_")]
    paired_agg = MetricsCollector.aggregate_seed_metrics(
        paired_raw, ["scenario", "lambda_rps"], paired_fields
    )
    MetricsCollector.save_to_csv(paired_raw, os.path.join(output_dir, "result_bun_loom_paired_raw.csv"))
    MetricsCollector.save_to_csv(paired_agg, os.path.join(output_dir, "result_bun_loom_paired.csv"))
    _print_row_summary(th3_agg, "TH3 Aggregated (Mixed 80/20)")
    _print_row_summary(factor_agg, "TH3 Policy Sensitivity")

    # Generate updated visualization figures
    generate_plots(output_dir, th1_agg, th1_bounded_agg, th2_agg, th3_agg, factor_agg)
    print(f"\nExperiments complete! CSVs and plots saved in '{output_dir}/'.")


def _series(rows: List[Dict[str, Any]], model_name: str, field: str) -> List[float]:
    return [r[field] for r in rows if r["model"] == model_name]


def _lambdas(rows: List[Dict[str, Any]], model_name: str) -> List[float]:
    return [r["lambda_rps"] for r in rows if r["model"] == model_name]


def generate_plots(
    output_dir: str,
    th1: List[Dict[str, Any]],
    th1_bounded: List[Dict[str, Any]],
    th2: List[Dict[str, Any]],
    th3: List[Dict[str, Any]],
    factor_rows: List[Dict[str, Any]],
) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")

    # 1. Figure 5.2.a: TH1 (I/O-bound: Unbounded M/M/inf vs Bounded M/M/1 verification)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    models_th1 = [
        ("Node.js (c=1)", "#e74c3c", "o", "-"),
        ("Bun (c=4)", "#3498db", "s", "--"),
        ("Java Loom (c=4)", "#27ae60", "d", "-"),
        ("Java Loom (c=8)", "#2ecc71", "^", ":"),
    ]
    for m, c, mk, ls in models_th1:
        xs = _lambdas(th1, m)
        ys = _series(th1, m, "mean_response_time_ms")
        yerr = _series(th1, m, "mean_response_time_ms_ci95")
        ax1.errorbar(xs, ys, yerr=yerr, marker=mk, color=c, linestyle=ls, label=f"{m} (c_IO=1000)", linewidth=2, capsize=3)
    ax1.axhline(20.0, color="gray", linestyle="-.", linewidth=1.2, label="Analytical M/M/∞ (20.0 ms)")
    ax1.set_title("TH1a: Unbounded I/O Concurrency (M/M/∞ Regime)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Arrival Rate λ (req/s)")
    ax1.set_ylabel("Mean Response Time E[r] (ms)")
    ax1.set_ylim(0, 40)
    ax1.legend(fontsize=8)

    xs_b = _lambdas(th1_bounded, "Bounded I/O (c_IO=1)")
    ys_b = _series(th1_bounded, "Bounded I/O (c_IO=1)", "mean_response_time_ms")
    yerr_b = _series(th1_bounded, "Bounded I/O (c_IO=1)", "mean_response_time_ms_ci95")
    exact_b = [erlang_c_theoretical(1, x, 50.0)["e_r_ms"] for x in xs_b]
    ax2.errorbar(xs_b, ys_b, yerr=yerr_b, marker="D", color="#9b59b6", linewidth=2, capsize=3, label="Simulated (c_IO=1)")
    ax2.plot(xs_b, exact_b, marker="x", color="black", linestyle="--", linewidth=1.5, label="Exact M/M/1 Theory")
    ax2.set_title("TH1b: Bounded I/O FIFO Verification (c_IO = 1)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Arrival Rate λ (req/s)")
    ax2.set_ylabel("Mean Response Time E[r] (ms)")
    ax2.legend(fontsize=9)

    plt.suptitle("TH1: Pure I/O-bound Workload (Mean ± 95% CI, 5 seeds)", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "figure_5_2_a_th1_io.png"), dpi=300)
    plt.close()

    # 2. Figure 5.2.b: TH2 (CPU-bound — ALL 4 configs including Java Loom c=8)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    models_th2 = [
        ("Node.js (c=1)", "#e74c3c", "o", "-"),
        ("Bun (c=4)", "#3498db", "s", "-"),
        ("Java Loom (c=4)", "#2ecc71", "^", "--"),
        ("Java Loom (c=8)", "#9b59b6", "D", "-"),
    ]
    for m, c, mk, ls in models_th2:
        xs = _lambdas(th2, m)
        thp = _series(th2, m, "throughput_rps")
        er = _series(th2, m, "mean_response_time_ms")
        er_ci = _series(th2, m, "mean_response_time_ms_ci95")
        ax1.plot(xs, thp, marker=mk, color=c, linestyle=ls, label=m, linewidth=2)
        ax2.errorbar(xs, er, yerr=er_ci, marker=mk, color=c, linestyle=ls, label=m, linewidth=2, capsize=3)

    ax1.axhline(20.0, color="#e74c3c", linestyle=":", alpha=0.6, label="Cap c=1 (20 rps)")
    ax1.axhline(80.0, color="#3498db", linestyle=":", alpha=0.6, label="Cap c=4 (80 rps)")
    ax1.axhline(160.0, color="#9b59b6", linestyle=":", alpha=0.6, label="Cap c=8 (160 rps)")
    ax1.set_title("Throughput vs Arrival Rate (T_meas=100s)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Arrival Rate λ (req/s)")
    ax1.set_ylabel("Throughput X (req/s)")
    ax1.legend(fontsize=8)

    ax2.set_yscale("log")
    ax2.set_title("Mean Response Time E[r] (Log Scale, Finite Horizon)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Arrival Rate λ (req/s)")
    ax2.set_ylabel("Mean Response Time E[r] (ms)")
    ax2.legend(fontsize=8)

    plt.suptitle("TH2: Pure CPU-bound Workload — Matched c=4 Workflows (5 seeds)", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "figure_5_2_b_th2_cpu.png"), dpi=300)
    plt.close()

    # 3. Figure 5.2.c: TH3 (Mixed — Overall Mean & IO-Task P99 vs TH1 Baseline)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))
    lambdas_th3 = _lambdas(th3, "Node.js (c=1)")
    x = np.arange(len(lambdas_th3))
    w = 0.2
    models_th3 = [
        ("Node.js (c=1)", "#e74c3c", -1.5 * w),
        ("Bun (c=4)", "#3498db", -0.5 * w),
        ("Java Loom (c=4)", "#2ecc71", 0.5 * w),
        ("Java Loom (c=8)", "#9b59b6", 1.5 * w),
    ]
    th1_p99_avg = sum(_series(th1, "Node.js (c=1)", "p99_response_time_ms")) / 3.0
    for m, c, offset in models_th3:
        mean_r = _series(th3, m, "mean_response_time_ms")
        mean_ci = _series(th3, m, "mean_response_time_ms_ci95")
        io_p99 = _series(th3, m, "io_req_p99_ms")
        io_p99_ci = _series(th3, m, "io_req_p99_ms_ci95")
        ax1.bar(x + offset, mean_r, w, yerr=mean_ci, label=m, color=c, alpha=0.88, capsize=2)
        ax2.bar(x + offset, io_p99, w, yerr=io_p99_ci, label=m, color=c, alpha=0.88, capsize=2)

    ax2.axhline(
        th1_p99_avg,
        color="black",
        linestyle="--",
        linewidth=1.3,
        label=f"TH1 Pure I/O P99 ({th1_p99_avg:.1f} ms)",
    )
    for ax, title_s, ylab in [
        (ax1, "Overall Mean Response Time E[r] (ms)", "Mean E[r] (ms)"),
        (ax2, "I/O-Task P99 Latency in TH3 vs TH1 Baseline", "IO_BOUND P99 Latency (ms)"),
    ]:
        ax.set_xticks(x)
        ax.set_xticklabels([f"λ={int(v)}" for v in lambdas_th3])
        ax.set_yscale("log")
        ax.set_xlabel("Arrival Rate λ (req/s)")
        ax.set_ylabel(ylab)
        ax.set_title(title_s, fontsize=11, fontweight="bold")
        ax.legend(fontsize=8)

    plt.suptitle("TH3: Mixed Workload (80% I/O + 20% CPU) — Async Runtimes (5 seeds)", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "figure_5_2_c_th3_mixed.png"), dpi=300)
    plt.close()

    # 4. Figure Factor Isolation: yield-on-I/O and CPU slots, with Bun/Loom parity.
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    factor_models = [
        ("Blocking c=1 (Hold I/O)", "#c0392b", "x", "--"),
        ("Async c=1 (Node/Fair)", "#e67e22", "o", "-"),
        ("Blocking c=4 (Hold I/O)", "#2980b9", "s", "--"),
        ("Async c=4 (Bun Workers)", "#3498db", "s", "-"),
        ("Async c=4 (Loom carriers)", "#27ae60", "^", "-"),
        ("Async c=8 (Loom)", "#8e44ad", "D", "-"),
    ]
    for m, c, mk, ls in factor_models:
        xs = _lambdas(factor_rows, m)
        er = _series(factor_rows, m, "mean_response_time_ms")
        er_ci = _series(factor_rows, m, "mean_response_time_ms_ci95")
        nleft = _series(factor_rows, m, "n_left")
        ax1.errorbar(xs, er, yerr=er_ci, marker=mk, color=c, linestyle=ls, label=m, linewidth=2, capsize=3)
        ax2.plot(xs, nleft, marker=mk, color=c, linestyle=ls, label=m, linewidth=2)

    ax1.set_yscale("log")
    ax1.set_title("Factor Isolation: Mean Latency E[r] (Log Scale)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Arrival Rate λ (req/s)")
    ax1.set_ylabel("Mean Response Time E[r] (ms)")
    ax1.legend(fontsize=8)

    ax2.set_title("Overload Backlog N_left at T_end = 120s", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Arrival Rate λ (req/s)")
    ax2.set_ylabel("Unfinished Requests in System (N_left)")
    ax2.legend(fontsize=8)

    plt.suptitle("TH3: CPU Slots and I/O Yield (Matched Bun/Loom Workflows)", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "figure_factor_isolation.png"), dpi=300)
    plt.close()


def main() -> None:
    root_dir = os.path.dirname(CURRENT_DIR)
    out_dir = os.path.join(root_dir, "output")
    run_experiments(output_dir=out_dir)


if __name__ == "__main__":
    main()
