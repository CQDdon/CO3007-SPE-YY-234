# CO3007 SPE — Discrete-Event Simulator & Experiment Guide

Bộ mô phỏng sự kiện rời rạc (`spe_simulator`) dùng **Python `asyncio` coroutines kết hợp lịch thời gian ảo `PriorityQueue` / `LadderQueue`** (`bkitevsim`), tập trung vào mô hình bất đồng bộ **non-blocking** (`yield_on_io=True`) cho ba cấu hình:
- **Node.js (`c=1`):** `1 × M/M/1` (single-threaded event loop).
- **Bun (`c=4, 4xM/M/1`):** `4` hàng đợi `M/M/1` độc lập chạy song song (tải Poisson tách ngẫu nhiên đều `λ/4` cho mỗi worker; không work-stealing giữa các worker).
- **Java Loom (`c=4`):** `M/M/4` (1 hàng đợi sẵn sàng FIFO chia sẻ chung cho `4` carrier threads, tự unmount khi gặp I/O).

---

## 1. Cấu trúc thư mục hiện tại

```text
├── run_simulation.py                      # Điểm chạy chính (gọi run_experiments.py)
├── verify_validation.py                   # Bộ kiểm định 5 Gates (Invariants, M/M/1 & 4xM/M/1 & M/M/4, Little's Law, Pooling Dominance, CSV/Plots)
├── hk261_spe_BKsyspeEvsim/
│   ├── bkitevsim/                         # Thư viện DES mẫu (giữ nguyên nguyên bản HEAD + 2 bugfix queue ở 114f5f4)
│   ├── run_experiments.py                 # Thực thi đa hạt giống (seeds 42..46, T_meas=100s) & vẽ 3 hình
│   ├── tests/
│   │   ├── test_queues.py                 # 4 unit tests cho LadderQueue & PriorityQueue
│   │   └── test_simulator_invariants.py   # 8 unit/trace tests (Examiner Repro #1/#2, Appendix A, 4xM/M/1 vs M/M/4, FIFO, WARMUP_END)
│   └── spe_simulator/
│       ├── models/
│       │   ├── event_types.py             # Enum SimEventType (ARRIVAL, WARMUP_END, CPU_START/COMPLETE, IO_START/COMPLETE, REQUEST_FINISH)
│       │   └── request.py                 # Request, RequestType, RequestState, wait_cpu/wait_io, clone()
│       ├── engine/
│       │   ├── base_simulator.py          # Engine asyncio virtual-time DES + FIFO cpu_queue/io_queue + window integrals
│       │   ├── node_simulator.py          # NodeSimulator (c=1, M/M/1)
│       │   ├── bun_simulator.py           # BunSimulator (mặc định c=4 workers = 4 x M/M/1 độc lập, hỗ trợ c=1 parity & round_robin)
│       │   └── loom_simulator.py          # LoomSimulator (mặc định c=4 carriers = M/M/4 chia sẻ FIFO chung)
│       ├── workload/
│       │   └── generator.py               # Poisson + Exp generators (TH1, TH2, TH3) & derive_seed() độc lập theo (TH, λ)
│       └── analytics/
│           └── metrics.py                 # Cửa sổ đo đồng bộ, Erlang-C chính xác, nearest-rank P95/P99, 95% Student-t CI
└── output/
    ├── result_th1.csv                     # TH1a: 100% I/O (c_IO=1000, M/M/∞)
    ├── result_th1_bounded_io.csv          # TH1b: 100% I/O giới hạn slot (c_IO=1, M/M/1 verification)
    ├── result_th2.csv                     # TH2: 100% CPU (Node M/M/1 vs Bun 4xM/M/1 vs Loom M/M/4; λ=10..100)
    ├── result_th3.csv                     # TH3: Hỗn hợp 80% I/O + 20% CPU (kèm P95/P99 tách riêng IO_BOUND & CPU_BOUND)
    ├── result_bun_4xmm1_vs_loom_mm4.csv   # Chênh lệch ghép cặp trên cùng trace: Bun (4xM/M/1) - Loom (M/M/4)
    ├── figure_5_2_a_th1_io.png            # Hình 5.2.a (TH1a M/M/∞ & TH1b M/M/1)
    ├── figure_5_2_b_th2_cpu.png           # Hình 5.2.b (TH2: Node M/M/1 vs Bun 4xM/M/1 vs Java Loom M/M/4)
    └── figure_5_2_c_th3_mixed.png         # Hình 5.2.c (TH3 Mean E[r] & IO_BOUND P99 vs baseline TH1)
```

---

## 2. Cách chạy & kiểm định

```bash
# 1. Chạy unit tests lõi (Queue + Simulator Invariants & 4xM/M/1 vs M/M/4)
python hk261_spe_BKsyspeEvsim/tests/test_queues.py
python hk261_spe_BKsyspeEvsim/tests/test_simulator_invariants.py

# 2. Chạy toàn bộ mô phỏng (5 seeds × [20s, 120s], xuất CSV + 3 biểu đồ)
python run_simulation.py

# 3. Chạy kiểm định toàn diện 5 Gates
python verify_validation.py
```
