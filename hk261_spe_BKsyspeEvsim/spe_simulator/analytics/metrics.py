"""Synchronized window metrics, exact Erlang-C analytical baselines, CI aggregation, and CSV I/O."""

from __future__ import annotations

import csv
import math
import os
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Sequence

from ..engine.base_simulator import BaseSimulator
from ..models.request import RequestType


# Two-sided Student-t 95% critical values for df = 1..30 (alpha = 0.05)
_T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    25: 2.060, 30: 2.042,
}


def _t_critical_95(n: int) -> float:
    if n <= 1:
        return 0.0
    df = n - 1
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    if df < 25:
        return _T_CRIT_95[max(k for k in _T_CRIT_95 if k <= df)]
    return 1.96


def nearest_rank_percentile(sorted_values: Sequence[float], p: float) -> float:
    """
    Compute the nearest-rank order statistic P_p = x_{(ceil(p/100 * N))}.
    Matches PE Design Specification Table 4 definition cleanly.
    """
    n = len(sorted_values)
    if n == 0:
        return float("nan")
    rank = math.ceil((p / 100.0) * n)
    idx = min(max(rank - 1, 0), n - 1)
    return sorted_values[idx]


def erlang_c_theoretical(c: int, lam: float, mu: float) -> Dict[str, Any]:
    """
    Compute exact analytical M/M/c (and M/M/1 when c=1) queueing metrics via Erlang-C.
    Returns times in milliseconds and rates/counts in standard units.
    """
    if c < 1 or mu <= 0.0 or lam < 0.0:
        raise ValueError(f"Invalid parameters: c={c}, lam={lam}, mu={mu}")

    rho = lam / (c * mu)
    if rho >= 1.0:
        return {
            "stable": False,
            "rho": rho,
            "utilization": 1.0,
            "p_queue": 1.0,
            "e_w_ms": math.inf,
            "e_r_ms": math.inf,
            "e_n": math.inf,
            "e_nq": math.inf,
            "throughput_cap_rps": c * mu,
        }

    a = lam / mu
    if a == 0.0:
        return {
            "stable": True,
            "rho": 0.0,
            "utilization": 0.0,
            "p_queue": 0.0,
            "e_w_ms": 0.0,
            "e_r_ms": 1000.0 / mu,
            "e_n": 0.0,
            "e_nq": 0.0,
            "throughput_cap_rps": c * mu,
        }

    # Log/iterative ratio accumulation avoids factorial overflow even for larger c
    sum_terms = 0.0
    term = 1.0
    for k in range(c):
        sum_terms += term
        term *= a / (k + 1)
    # Now term == a^c / c!
    queue_term = term / (1.0 - rho)
    p0 = 1.0 / (sum_terms + queue_term)
    p_q = queue_term * p0

    denom = c * mu - lam
    e_w_sec = p_q / denom
    e_r_sec = e_w_sec + (1.0 / mu)
    e_n = lam * e_r_sec
    e_nq = lam * e_w_sec

    return {
        "stable": True,
        "rho": rho,
        "utilization": rho,
        "p_queue": p_q,
        "e_w_ms": e_w_sec * 1000.0,
        "e_r_ms": e_r_sec * 1000.0,
        "e_n": e_n,
        "e_nq": e_nq,
        "throughput_cap_rps": c * mu,
    }


def mm_inf_theoretical(lam: float, mu: float) -> Dict[str, Any]:
    """Exact analytical M/M/infinity metrics (infinite servers, zero queueing)."""
    e_r_sec = 1.0 / mu
    return {
        "stable": True,
        "rho": 0.0,
        "p_queue": 0.0,
        "e_w_ms": 0.0,
        "e_r_ms": e_r_sec * 1000.0,
        "e_n": lam * e_r_sec,
        "e_nq": 0.0,
    }


class MetricsCollector:
    """Computes synchronized measurement-window metrics and multi-seed confidence intervals."""

    @staticmethod
    def calculate_metrics(sim: BaseSimulator, arrival_rate: float) -> Dict[str, Any]:
        """
        Compute all metrics strictly over the synchronized measurement window
        [sim.window_start_time, sim.sim_end_time].
        """
        t_meas = sim.sim_end_time - sim.window_start_time
        completed = sim.window_completed_requests
        n_comp = len(completed)

        if t_meas <= 0.0:
            throughput = 0.0
            arrival_meas = 0.0
            cpu_util = 0.0
            core_util = 0.0
            io_util = 0.0
            avg_cpu_q = 0.0
            avg_io_q = 0.0
            e_n_measured = 0.0
        else:
            throughput = n_comp / t_meas
            arrival_meas = sim.window_arrivals / t_meas
            cpu_util = sim.area_cpu_busy / (sim.cpu_slots * t_meas)
            core_util = sim.area_cpu_compute / (sim.cpu_slots * t_meas)
            io_util = (
                sim.area_io_busy / (sim.io_slots * t_meas)
                if sim.io_slots is not None
                else 0.0
            )
            avg_cpu_q = sim.area_cpu_queue / t_meas
            avg_io_q = sim.area_io_queue / t_meas
            e_n_measured = sim.area_requests / t_meas

        if n_comp > 0:
            resp_ms = sorted((r.response_time or 0.0) * 1000.0 for r in completed)
            wait_total_ms = [(r.wait_cpu + r.wait_io) * 1000.0 for r in completed]
            wait_cpu_ms = [r.wait_cpu * 1000.0 for r in completed]
            wait_io_ms = [r.wait_io * 1000.0 for r in completed]

            mean_r = sum(resp_ms) / n_comp
            p95_r = nearest_rank_percentile(resp_ms, 95.0)
            p99_r = nearest_rank_percentile(resp_ms, 99.0)
            mean_w = sum(wait_total_ms) / n_comp
            mean_w_cpu = sum(wait_cpu_ms) / n_comp
            mean_w_io = sum(wait_io_ms) / n_comp
            e_n_little = throughput * (mean_r / 1000.0)
            e_n_little_theoretical = arrival_rate * (mean_r / 1000.0)
            little_err_pct = (
                abs(e_n_measured - e_n_little) / e_n_measured * 100.0
                if e_n_measured > 0.0
                else 0.0
            )
            io_resp_ms = sorted(
                (r.response_time or 0.0) * 1000.0
                for r in completed
                if r.req_type == RequestType.IO_BOUND
            )
            cpu_resp_ms = sorted(
                (r.response_time or 0.0) * 1000.0
                for r in completed
                if r.req_type == RequestType.CPU_BOUND
            )
            io_req_mean = sum(io_resp_ms) / len(io_resp_ms) if io_resp_ms else float("nan")
            io_req_p95 = nearest_rank_percentile(io_resp_ms, 95.0)
            io_req_p99 = nearest_rank_percentile(io_resp_ms, 99.0)
            cpu_req_mean = sum(cpu_resp_ms) / len(cpu_resp_ms) if cpu_resp_ms else float("nan")
            cpu_req_p95 = nearest_rank_percentile(cpu_resp_ms, 95.0)
            cpu_req_p99 = nearest_rank_percentile(cpu_resp_ms, 99.0)
        else:
            mean_r = float("nan")
            p95_r = float("nan")
            p99_r = float("nan")
            mean_w = float("nan")
            mean_w_cpu = float("nan")
            mean_w_io = float("nan")
            e_n_little = float("nan")
            e_n_little_theoretical = float("nan")
            little_err_pct = float("nan")
            io_req_mean = float("nan")
            io_req_p95 = float("nan")
            io_req_p99 = float("nan")
            cpu_req_mean = float("nan")
            cpu_req_p95 = float("nan")
            cpu_req_p99 = float("nan")

        def _r4(val: float) -> float:
            return round(val, 4) if not math.isnan(val) else float("nan")

        return {
            "model": sim.name,
            "cpu_slots": sim.cpu_slots,
            "io_slots": sim.io_slots if sim.io_slots is not None else -1,
            "yield_on_io": sim.yield_on_io,
            "lambda_rps": arrival_rate,
            "warmup_time_s": round(sim.window_start_time, 6),
            "sim_end_time_s": round(sim.sim_end_time, 6),
            "sim_time_s": round(t_meas, 6),
            "total_arrivals": sim.window_arrivals,
            "total_completed": n_comp,
            "n_left": sim.n_left,
            "throughput_rps": round(throughput, 4),
            "arrival_rate_measured_rps": round(arrival_meas, 4),
            "cpu_utilization": round(cpu_util, 6),
            "core_utilization": round(core_util, 6),
            "io_utilization": round(io_util, 6),
            "mean_response_time_ms": _r4(mean_r),
            "p95_response_time_ms": _r4(p95_r),
            "p99_response_time_ms": _r4(p99_r),
            "io_req_mean_ms": _r4(io_req_mean),
            "io_req_p95_ms": _r4(io_req_p95),
            "io_req_p99_ms": _r4(io_req_p99),
            "cpu_req_mean_ms": _r4(cpu_req_mean),
            "cpu_req_p95_ms": _r4(cpu_req_p95),
            "cpu_req_p99_ms": _r4(cpu_req_p99),
            "mean_waiting_time_ms": _r4(mean_w),
            "mean_wait_cpu_ms": _r4(mean_w_cpu),
            "mean_wait_io_ms": _r4(mean_w_io),
            "avg_cpu_queue_len": round(avg_cpu_q, 4),
            "avg_io_queue_len": round(avg_io_q, 4),
            "e_n_measured": round(e_n_measured, 4),
            "e_n_little": _r4(e_n_little),
            "e_n_little_theoretical": _r4(e_n_little_theoretical),
            "little_law_rel_error_pct": _r4(little_err_pct),
            "events_processed": sim.events_processed,
        }

    @staticmethod
    def aggregate_seed_metrics(
        rows: List[Dict[str, Any]],
        group_keys: Sequence[str],
        numeric_fields: Sequence[str],
    ) -> List[Dict[str, Any]]:
        """
        Aggregate repeated seed runs into mean and 95% Student-t CI half-width
        columns (``<field>`` = mean, ``<field>_ci95`` = CI half-width).
        """
        grouped: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
        order: List[tuple] = []
        for row in rows:
            key = tuple(row[k] for k in group_keys)
            if key not in grouped:
                order.append(key)
            grouped[key].append(row)

        aggregated: List[Dict[str, Any]] = []
        for key in order:
            group = grouped[key]
            out: Dict[str, Any] = {k: group[0][k] for k in group_keys}
            out["n_seeds"] = len(group)
            for field in numeric_fields:
                vals = [
                    float(r[field])
                    for r in group
                    if field in r and r[field] is not None and not math.isnan(float(r[field]))
                ]
                if not vals:
                    out[field] = float("nan")
                    out[f"{field}_ci95"] = float("nan")
                    continue
                n = len(vals)
                mean_val = sum(vals) / n
                if n > 1:
                    var = sum((v - mean_val) ** 2 for v in vals) / (n - 1)
                    se = math.sqrt(var / n)
                    ci95 = _t_critical_95(n) * se
                else:
                    ci95 = 0.0
                out[field] = round(mean_val, 4)
                out[f"{field}_ci95"] = round(ci95, 4)
            aggregated.append(out)
        return aggregated

    @staticmethod
    def save_to_csv(metrics_list: Iterable[Dict[str, Any]], filepath: str) -> None:
        """Persist list of metric dicts cleanly to CSV."""
        rows = list(metrics_list)
        if not rows:
            return
        os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
        fieldnames = list(rows[0].keys())
        with open(filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
