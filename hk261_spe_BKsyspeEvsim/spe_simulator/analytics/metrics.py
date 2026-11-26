import csv
import numpy as np
from typing import List, Dict, Any, Optional
from ..models.request import Request, RequestType
from ..engine.base_simulator import BaseSimulator


class MetricsCollector:
    """
    Collector and analyzer for simulation output metrics.
    Calculates E[r], E[w], X, P95, P99, Utilization, and Little's Law validation.
    """
    @staticmethod
    def calculate_metrics(
        sim: BaseSimulator,
        arrival_rate: float,
        warmup_fraction: float = 0.1
    ) -> Dict[str, Any]:
        """
        Calculate summary performance metrics for a completed simulation run.
        Optionally discard warmup_fraction of completed requests to eliminate transient effects.
        """
        completed = sim.completed_requests
        if not completed:
            return {
                "model": sim.name,
                "arrival_rate": arrival_rate,
                "total_completed": 0,
                "throughput": 0.0,
                "mean_response_time_ms": 0.0,
                "mean_waiting_time_ms": 0.0,
                "p95_response_time_ms": 0.0,
                "p99_response_time_ms": 0.0,
                "utilization": 0.0,
                "e_n_measured": 0.0,
                "e_n_littles_law": 0.0,
                "littles_law_error_pct": 0.0
            }

        # Filter warmup
        warmup_idx = int(len(completed) * warmup_fraction)
        steady_state = completed[warmup_idx:] if warmup_idx < len(completed) else completed

        resp_times = np.array([r.response_time * 1000.0 for r in steady_state if r.response_time is not None])
        wait_times = np.array([r.waiting_time * 1000.0 for r in steady_state if r.waiting_time is not None])

        total_sim_time = sim.sim_end_time - sim.sim_start_time if sim.sim_end_time > sim.sim_start_time else 1.0
        throughput = len(completed) / total_sim_time

        # Mean and percentiles
        mean_r = float(np.mean(resp_times)) if len(resp_times) > 0 else 0.0
        mean_w = float(np.mean(wait_times)) if len(wait_times) > 0 else 0.0
        p95_r = float(np.percentile(resp_times, 95)) if len(resp_times) > 0 else 0.0
        p99_r = float(np.percentile(resp_times, 99)) if len(resp_times) > 0 else 0.0

        # CPU Utilization
        cpu_util = (sim.area_cpu_busy / (sim.cpu_slots * total_sim_time)) if total_sim_time > 0 else 0.0

        # Little's Law verification: E[n] = lambda * E[r]
        e_n_measured = (sim.area_requests / total_sim_time) if total_sim_time > 0 else 0.0
        e_n_little = arrival_rate * (mean_r / 1000.0)
        error_pct = (abs(e_n_measured - e_n_little) / e_n_little * 100.0) if e_n_little > 0 else 0.0

        # Breakdown by request type
        io_requests = [r for r in steady_state if r.req_type == RequestType.IO_BOUND]
        cpu_requests = [r for r in steady_state if r.req_type == RequestType.CPU_BOUND]

        io_resp = np.array([r.response_time * 1000.0 for r in io_requests if r.response_time is not None])
        cpu_resp = np.array([r.response_time * 1000.0 for r in cpu_requests if r.response_time is not None])

        io_p95 = float(np.percentile(io_resp, 95)) if len(io_resp) > 0 else 0.0
        io_p99 = float(np.percentile(io_resp, 99)) if len(io_resp) > 0 else 0.0
        io_mean = float(np.mean(io_resp)) if len(io_resp) > 0 else 0.0

        cpu_p95 = float(np.percentile(cpu_resp, 95)) if len(cpu_resp) > 0 else 0.0
        cpu_p99 = float(np.percentile(cpu_resp, 99)) if len(cpu_resp) > 0 else 0.0
        cpu_mean = float(np.mean(cpu_resp)) if len(cpu_resp) > 0 else 0.0

        return {
            "model": sim.name,
            "cpu_slots": sim.cpu_slots,
            "arrival_rate": arrival_rate,
            "total_completed": len(completed),
            "sim_duration_s": round(total_sim_time, 4),
            "throughput_req_s": round(throughput, 4),
            "mean_response_time_ms": round(mean_r, 4),
            "mean_waiting_time_ms": round(mean_w, 4),
            "p95_response_time_ms": round(p95_r, 4),
            "p99_response_time_ms": round(p99_r, 4),
            "cpu_utilization": round(cpu_util, 4),
            "e_n_measured": round(e_n_measured, 4),
            "e_n_littles_law": round(e_n_little, 4),
            "littles_law_error_pct": round(error_pct, 2),
            "io_mean_ms": round(io_mean, 4),
            "io_p95_ms": round(io_p95, 4),
            "io_p99_ms": round(io_p99, 4),
            "cpu_mean_ms": round(cpu_mean, 4),
            "cpu_p95_ms": round(cpu_p95, 4),
            "cpu_p99_ms": round(cpu_p99, 4)
        }

    @staticmethod
    def export_csv(records: List[Dict[str, Any]], filepath: str):
        """Export records to CSV file."""
        if not records:
            return
        keys = list(records[0].keys())
        with open(filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(records)
