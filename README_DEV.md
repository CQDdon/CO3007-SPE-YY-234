# CO3007 SPE — Discrete-Event Simulator & Experiment Guide

Bộ mô phỏng sự kiện rời rạc (`spe_simulator`) dùng **Python `asyncio` coroutines kết hợp lịch thời gian ảo `PriorityQueue` / `LadderQueue`** (`bkitevsim`), mô hình hóa hệ thống hàng đợi $M/M/c$ ($c \in \{1, 4, 8\}$), tài nguyên I/O giới hạn ($c_{IO}$ + FIFO `deque`), và phân tách 2 nhân tố nhân quả: **số lượng CPU worker ($c$)** vs **chính sách lập lịch I/O (`yield_on_io`)**.

---

## 1. Cấu trúc thư mục hiện tại

```text
├── run_simulation.py                      # Điểm chạy chính (gọi run_experiments.py)
├── verify_validation.py                   # Bộ kiểm định 5 Gates (Invariants, Erlang-C, Little's Law, 2-Factor, CSV/Plots)
├── hk261_spe_BKsyspeEvsim/
│   ├── bkitevsim/                         # Thư viện DES mẫu (giữ nguyên nguyên bản HEAD + 2 bugfix queue ở 114f5f4)
│   ├── run_experiments.py                 # Thực thi đa hạt giống (seeds 42..46, T_meas=100s) & vẽ 4 hình
│   ├── tests/
│   │   ├── test_queues.py                 # 4 unit tests cho LadderQueue & PriorityQueue
│   │   └── test_simulator_invariants.py   # 6 unit/trace tests (Examiner Repro #1/#2, Appendix A, FIFO, WARMUP_END)
│   └── spe_simulator/
│       ├── models/
│       │   ├── event_types.py             # Enum SimEventType (ARRIVAL, WARMUP_END, CPU_START/COMPLETE, IO_START/COMPLETE, REQUEST_FINISH)
│       │   └── request.py                 # Request, RequestType, RequestState, wait_cpu/wait_io, clone()
│       ├── engine/
│       │   ├── base_simulator.py          # Engine asyncio virtual-time DES + FIFO cpu_queue/io_queue + yield_on_io + window integrals
│       │   ├── node_simulator.py          # NodeSimulator (mặc định c=1, io_slots=1000, yield_on_io=True)
│       │   ├── bun_simulator.py           # BunSimulator (mặc định c=4, io_slots=1000, yield_on_io=True; hỗ trợ c=1 parity & Blocking)
│       │   └── loom_simulator.py          # LoomSimulator (mặc định c=8, hỗ trợ c=4 & Blocking yield_on_io=False)
│       ├── workload/
│       │   └── generator.py               # Poisson + Exp generators (TH1, TH2, TH3) & derive_seed() độc lập theo (TH, λ)
│       └── analytics/
│           └── metrics.py                 # Cửa sổ đo đồng bộ, Erlang-C chính xác, nearest-rank P95/P99, 95% Student-t CI
└── output/
    ├── result_th1.csv                     # TH1a: 100% I/O (c_IO=1000, M/M/∞)
    ├── result_th1_bounded_io.csv          # TH1b: 100% I/O giới hạn slot (c_IO=1, M/M/1 verification)
    ├── result_th2.csv                     # TH2: 100% CPU (c=1, 4, 8; λ=10..140)
    ├── result_th3.csv                     # TH3: Hỗn hợp 80% I/O + 20% CPU (gồm cả P95/P99 tách riêng IO_BOUND & CPU_BOUND)
    ├── result_factor_isolation.csv        # Ma trận phân tách 2 nhân tố: c ∈ {1,4,8} × yield_on_io ∈ {True,False} + Bun c=1 parity
    ├── figure_5_2_a_th1_io.png            # Hình 5.2.a (TH1a M/M/∞ & TH1b M/M/1)
    ├── figure_5_2_b_th2_cpu.png           # Hình 5.2.b (TH2 đầy đủ Node c=1, Bun c=4, Java Loom c=4 & c=8)
    ├── figure_5_2_c_th3_mixed.png         # Hình 5.2.c (TH3 Mean E[r] & I/O-Task P99 so với baseline TH1)
    └── figure_factor_isolation.png        # Biểu đồ phân tách 2 nhân tố & backlog N_left tại T_end=120s
```

---

## 2. Yêu cầu môi trường & Cách chạy

Yêu cầu Python 3.9+ cùng `matplotlib` và `numpy`.

```bash
# 1. Chạy unit tests lõi (Queue + Simulator Invariants / Examiner Repros)
python hk261_spe_BKsyspeEvsim/tests/test_queues.py
python hk261_spe_BKsyspeEvsim/tests/test_simulator_invariants.py

# 2. Chạy toàn bộ mô phỏng (5 seeds × [20s, 120s], sinh CSV + 4 biểu đồ trong output/)
python run_simulation.py

# 3. Chạy kiểm định toàn diện 5 Gates (Invariants, Erlang-C, Little's Law & Overload, 2-Factor Isolation, Deliverables)
python verify_validation.py
```

---

## 3. Quy ước mô hình & Giải thích kết quả đầu ra

1. **Cửa sổ đo đồng bộ `[WARMUP_TIME_S=20.0, UNTIL_TIME_S=120.0]` (`T_meas = 100.0s`):**
   - Sự kiện `WARMUP_END` tại `t = 20.0s` reset toàn bộ tích phân diện tích (`area_requests`, `area_cpu_busy`, `area_cpu_compute`, `area_io_busy`, `area_cpu_queue`, `area_io_queue`) và bộ đếm request trong cửa sổ đo.
   - Tại `t = 120.0s`, tích phân được đóng đúng tới mốc cutoff và đếm `n_left` (số request đã đến hệ thống nhưng chưa hoàn thành).
2. **Định nghĩa các cột mới trong CSV (`output/result_*.csv`):**
   - Mọi metric số học đều có cặp `<col>` (trung bình 5 hạt giống) và `<col>_ci95` (nửa độ rộng khoảng tin cậy 95% theo phân phối Student-$t$).
   - `cpu_utilization`: Tỷ lệ chiếm giữ worker slot (`area_cpu_busy / (cpu_slots * sim_time_s)`). Khi `yield_on_io=True`, bằng đúng `core_utilization`; khi `yield_on_io=False`, phản ánh tình trạng worker bị giữ khi chờ I/O dù CPU vật lý (`core_utilization`) đang rỗi.
   - `io_utilization`: Tỷ lệ bận của tập tài nguyên I/O (`area_io_busy / (io_slots * sim_time_s)`).
   - `io_req_p95_ms`, `io_req_p99_ms`: Phân vị nearest-rank $P_{95}, P_{99}$ tính riêng cho nhóm request `IO_BOUND` (giải thích trực tiếp ảnh hưởng nghẽn CPU event loop lên tác vụ I/O trong TH3).
   - `e_n_measured` vs `e_n_little`: $E[n]_{\text{đo}} = \frac{1}{T_{\text{meas}}}\int N(t)\,dt$ so sánh với $X \cdot E[r]$. Chỉ áp dụng định luật Little cho vùng ổn định ($\rho < 1$).
3. **Tính công bằng hàng đợi (`Bun c=4` vs `Java Loom c=4`):**
   - Ở cấp độ mô hình hàng đợi thuần túy với cùng `(c=4, yield_on_io=True)`, `Bun (c=4)` và `Java Loom (c=4)` tương đương thuật toán ($M/M/4$). Sự khác biệt hiệu năng của `Java Loom` trong TH2/TH3 đến từ (a) chính sách `yield_on_io=True` so với blocking thread-per-request (`yield_on_io=False`), và/hoặc (b) khả năng mở rộng carrier pool lên `c=8`.
