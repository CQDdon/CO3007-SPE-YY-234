#!/usr/bin/env python3
"""
Experiment Runner for CO3007 Discrete-Event Simulation.
Simulates Node.js, Bun, and Java Spring Loom under 3 benchmark scenarios:
- TH1: 100% I/O-bound (mu_io = 50 req/s, lambda in [10, 25, 40])
- TH2: 100% CPU-bound (mu_cpu = 20 req/s, lambda in [10, 20, 40, 80, 100])
- TH3: 80% I/O + 20% CPU (mu_io = 50, mu_cpu = 20, lambda in [10, 25, 40, 70, 90])

Exports clean CSV results and generates visualization charts matching Design.docx.md specifications.
"""

import os
import sys
import argparse
import matplotlib.pyplot as plt
import numpy as np

# Ensure hk261_spe_BKsyspeEvsim is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from spe_simulator.workload.generator import WorkloadGenerator
from spe_simulator.engine.node_simulator import NodeSimulator
from spe_simulator.engine.bun_simulator import BunSimulator
from spe_simulator.engine.loom_simulator import LoomSimulator
from spe_simulator.analytics.metrics import MetricsCollector


def run_th1(output_dir: str, n_requests: int = 3000, seed: int = 42):
    """Run Scenario TH1: 100% I/O tasks."""
    print("=" * 70)
    print("RUNNING SCENARIO TH1: 100% I/O-BOUND (mu_io = 50 req/s)")
    print("=" * 70)

    lambdas = [10.0, 25.0, 40.0]
    gen = WorkloadGenerator(seed=seed)
    records = []

    for lam in lambdas:
        base_workload = gen.generate_th1(n_requests=n_requests, arrival_rate=lam, mu_io=50.0)

        # 4 model variations: Node (c=1), Bun (c=4), Loom (c=4), Loom (c=8)
        simulators = [
            NodeSimulator(),
            BunSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=8),
        ]

        for sim in simulators:
            workload = WorkloadGenerator.clone_requests(base_workload)
            sim.load_workload(workload)
            sim.run()
            metrics = MetricsCollector.calculate_metrics(sim, arrival_rate=lam)
            metrics["scenario"] = "TH1"
            records.append(metrics)
            print(f"[{sim.name:<18}] lambda={lam:>4.1f} req/s -> E[r]={metrics['mean_response_time_ms']:>7.3f} ms, "
                  f"E[w]={metrics['mean_waiting_time_ms']:>6.3f} ms, X={metrics['throughput_req_s']:>6.2f} req/s, "
                  f"E[n]_meas={metrics['e_n_measured']:>6.4f}, E[n]_theo={metrics['e_n_littles_law']:>6.4f}")

    csv_path = os.path.join(output_dir, "result_th1.csv")
    MetricsCollector.export_csv(records, csv_path)
    print(f"\n[OK] Exported TH1 results to {csv_path}")
    return records


def run_th2(output_dir: str, n_requests: int = 3000, seed: int = 42):
    """Run Scenario TH2: 100% CPU tasks."""
    print("\n" + "=" * 70)
    print("RUNNING SCENARIO TH2: 100% CPU-BOUND (mu_cpu = 20 req/s)")
    print("=" * 70)

    lambdas = [10.0, 20.0, 40.0, 80.0, 100.0]
    gen = WorkloadGenerator(seed=seed)
    records = []

    for lam in lambdas:
        base_workload = gen.generate_th2(n_requests=n_requests, arrival_rate=lam, mu_cpu=20.0)

        simulators = [
            NodeSimulator(),
            BunSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=8),
        ]

        for sim in simulators:
            workload = WorkloadGenerator.clone_requests(base_workload)
            sim.load_workload(workload)
            sim.run()
            metrics = MetricsCollector.calculate_metrics(sim, arrival_rate=lam)
            metrics["scenario"] = "TH2"
            records.append(metrics)
            print(f"[{sim.name:<18}] lambda={lam:>5.1f} req/s -> E[r]={metrics['mean_response_time_ms']:>9.2f} ms, "
                  f"P95={metrics['p95_response_time_ms']:>9.2f} ms, X={metrics['throughput_req_s']:>6.2f} req/s, "
                  f"U={metrics['cpu_utilization']*100:>5.1f}%")

    csv_path = os.path.join(output_dir, "result_th2.csv")
    MetricsCollector.export_csv(records, csv_path)
    print(f"\n[OK] Exported TH2 results to {csv_path}")
    return records


def run_th3(output_dir: str, n_requests: int = 3000, seed: int = 42):
    """Run Scenario TH3: 80% I/O, 20% CPU tasks."""
    print("\n" + "=" * 70)
    print("RUNNING SCENARIO TH3: 80% I/O + 20% CPU (mu_io = 50, mu_cpu = 20)")
    print("=" * 70)

    lambdas = [10.0, 25.0, 40.0, 70.0, 90.0]
    gen = WorkloadGenerator(seed=seed)
    records = []

    for lam in lambdas:
        base_workload = gen.generate_th3(
            n_requests=n_requests,
            arrival_rate=lam,
            p_io=0.8,
            mu_io=50.0,
            mu_cpu=20.0
        )

        simulators = [
            NodeSimulator(),
            BunSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=4),
            LoomSimulator(cpu_slots=8),
        ]

        for sim in simulators:
            workload = WorkloadGenerator.clone_requests(base_workload)
            sim.load_workload(workload)
            sim.run()
            metrics = MetricsCollector.calculate_metrics(sim, arrival_rate=lam)
            metrics["scenario"] = "TH3"
            records.append(metrics)
            print(f"[{sim.name:<18}] lambda={lam:>4.1f} req/s -> E[r]={metrics['mean_response_time_ms']:>7.2f} ms, "
                  f"IO_P95={metrics['io_p95_ms']:>7.2f} ms, IO_P99={metrics['io_p99_ms']:>7.2f} ms, "
                  f"CPU_P95={metrics['cpu_p95_ms']:>7.2f} ms, U={metrics['cpu_utilization']*100:>5.1f}%")

    csv_path = os.path.join(output_dir, "result_th3.csv")
    MetricsCollector.export_csv(records, csv_path)
    print(f"\n[OK] Exported TH3 results to {csv_path}")
    return records


def plot_charts(records_th1, records_th2, records_th3, output_dir: str):
    """Generate the exact charts requested in Design.docx.md Section 5.2."""
    plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')

    # 1. Figure 5.2.a: I/O Response Time vs Arrival Rate
    plt.figure(figsize=(8, 5))
    models_to_plot = ["Node.js", "Bun", "Java Loom (c=4)", "Java Loom (c=8)"]
    colors = {"Node.js": "#2b5c8f", "Bun": "#e07a5f", "Java Loom (c=4)": "#3d405b", "Java Loom (c=8)": "#81b29a"}
    markers = {"Node.js": "o", "Bun": "s", "Java Loom (c=4)": "^", "Java Loom (c=8)": "d"}

    for model_name in models_to_plot:
        rows = [r for r in records_th1 if r["model"] == model_name]
        if rows:
            xs = [r["arrival_rate"] for r in rows]
            ys = [r["mean_response_time_ms"] for r in rows]
            plt.plot(xs, ys, marker=markers.get(model_name, "o"), label=model_name, color=colors.get(model_name, "black"), linewidth=2)

    plt.title("Hinh 5.2.a: Anh huong cua task I/O den thoi gian dap ung E[r] (TH1: 100% I/O)", fontsize=12, fontweight="bold")
    plt.xlabel("Toc do den lambda (req/s)", fontsize=11)
    plt.ylabel("Thoi gian dap ung trung binh E[r] (ms)", fontsize=11)
    plt.ylim(0, 30)
    plt.legend()
    plt.tight_layout()
    fig_a_path = os.path.join(output_dir, "figure_5_2_a_io_response_time.png")
    plt.savefig(fig_a_path, dpi=300)
    plt.close()
    print(f"[OK] Saved chart: {fig_a_path}")

    # 2. Figure 5.2.b: CPU Throughput and Latency Bottleneck
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

    for model_name in ["Node.js", "Bun", "Java Loom (c=4)"]:
        rows = [r for r in records_th2 if r["model"] == model_name]
        if rows:
            xs = [r["arrival_rate"] for r in rows]
            tp = [r["throughput_req_s"] for r in rows]
            er = [r["mean_response_time_ms"] for r in rows]
            ax1.plot(xs, tp, marker=markers.get(model_name, "o"), label=model_name, color=colors.get(model_name, "black"), linewidth=2)
            ax2.plot(xs, er, marker=markers.get(model_name, "o"), label=model_name, color=colors.get(model_name, "black"), linewidth=2)

    ax1.plot([0, 100], [0, 100], "k--", alpha=0.5, label="Ideal Line (X = lambda)")
    ax1.set_title("Hinh 5.2.b (Trai): Thong luong he thong (Throughput)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Tai den lambda (req/s)", fontsize=10)
    ax1.set_ylabel("Throughput (req/s)", fontsize=10)
    ax1.legend()

    ax2.set_title("Hinh 5.2.b (Phai): Do tre trung binh E[r] (Bottleneck)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Tai den lambda (req/s)", fontsize=10)
    ax2.set_ylabel("Mean Response Time E[r] (ms)", fontsize=10)
    ax2.set_yscale("log")
    ax2.legend()

    plt.tight_layout()
    fig_b_path = os.path.join(output_dir, "figure_5_2_b_cpu_throughput_bottleneck.png")
    plt.savefig(fig_b_path, dpi=300)
    plt.close()
    print(f"[OK] Saved chart: {fig_b_path}")

    # 3. Figure 5.2.c: Grouped Bar Chart comparing I/O P95 and P99 between TH1 and TH3
    fig, ax = plt.subplots(figsize=(10, 6))
    eval_lambdas = [10.0, 25.0, 40.0]
    bar_width = 0.2
    indices = np.arange(len(eval_lambdas))

    # Compare for Node.js
    th1_node = [r for r in records_th1 if r["model"] == "Node.js" and r["arrival_rate"] in eval_lambdas]
    th3_node = [r for r in records_th3 if r["model"] == "Node.js" and r["arrival_rate"] in eval_lambdas]

    th1_p95 = [r["p95_response_time_ms"] for r in th1_node]
    th1_p99 = [r["p99_response_time_ms"] for r in th1_node]
    th3_io_p95 = [r["io_p95_ms"] for r in th3_node]
    th3_io_p99 = [r["io_p99_ms"] for r in th3_node]

    ax.bar(indices - 1.5 * bar_width, th1_p95, bar_width, label="TH1 (100% I/O) - P95", color="#a8dadc")
    ax.bar(indices - 0.5 * bar_width, th1_p99, bar_width, label="TH1 (100% I/O) - P99", color="#457b9d")
    ax.bar(indices + 0.5 * bar_width, th3_io_p95, bar_width, label="TH3 (Mix 20% CPU) - IO P95", color="#f4a261")
    ax.bar(indices + 1.5 * bar_width, th3_io_p99, bar_width, label="TH3 (Mix 20% CPU) - IO P99", color="#e76f51")

    ax.set_title("Hinh 5.2.c: So sanh do tre P95 va P99 cua task I/O (Node.js) giua TH1 va TH3", fontsize=11, fontweight="bold")
    ax.set_xlabel("Toc do den lambda (req/s)", fontsize=10)
    ax.set_ylabel("Do tre (ms)", fontsize=10)
    ax.set_xticks(indices)
    ax.set_xticklabels([f"lambda = {int(l)}" for l in eval_lambdas])
    ax.legend()

    plt.tight_layout()
    fig_c_path = os.path.join(output_dir, "figure_5_2_c_io_p95_p99_comparison.png")
    plt.savefig(fig_c_path, dpi=300)
    plt.close()
    print(f"[OK] Saved chart: {fig_c_path}")


def main():
    parser = argparse.ArgumentParser(description="Run discrete-event simulation benchmarks for CO3007.")
    parser.add_argument("--n_requests", type=int, default=3000, help="Number of requests per simulation run")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    parser.add_argument("--output_dir", type=str, default=None, help="Output directory for CSVs and figures")
    args = parser.parse_args()

    # Determine default output directories
    if args.output_dir:
        out_dirs = [args.output_dir]
    else:
        root_btl = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
        out_dirs = [
            os.path.join(root_btl, "output"),
            os.path.join(SCRIPT_DIR, "output")
        ]

    for d in out_dirs:
        os.makedirs(d, exist_ok=True)

    primary_out = out_dirs[0]
    print(f"Simulation Output Directory: {primary_out}")

    rec_th1 = run_th1(primary_out, n_requests=args.n_requests, seed=args.seed)
    rec_th2 = run_th2(primary_out, n_requests=args.n_requests, seed=args.seed)
    rec_th3 = run_th3(primary_out, n_requests=args.n_requests, seed=args.seed)

    plot_charts(rec_th1, rec_th2, rec_th3, primary_out)

    # Sync to secondary output dir if present
    if len(out_dirs) > 1:
        import shutil
        for fname in os.listdir(primary_out):
            src = os.path.join(primary_out, fname)
            dst = os.path.join(out_dirs[1], fname)
            if os.path.isfile(src):
                shutil.copy2(src, dst)
        print(f"[OK] Synchronized all outputs to secondary directory: {out_dirs[1]}")

    print("\n" + "=" * 70)
    print("ALL 3 BENCHMARK SCENARIOS COMPLETED SUCCESSFULLY!")
    print("=" * 70)


if __name__ == '__main__':
    main()
