# Báo Cáo Triển Khai Khắc Phục & Đối Chiếu Examiner (CO3007 SPE)

Tài liệu này tổng hợp toàn bộ chỉnh sửa kỹ thuật đã triển khai để xử lý các phát hiện **P0 / P1 / P2** từ [Examiner_Review.pdf](file:///e:/File/hoc/BK/261-PE/BTL/Examiner_Review.pdf) và [VALIDATION_AUDIT_REPORT.md](file:///e:/File/hoc/BK/261-PE/BTL/VALIDATION_AUDIT_REPORT.md), theo phạm vi chính thức của nhóm: tập trung vào mô hình **non-blocking** cho 3 kiến trúc **`Node.js (c=1, 1×M/M/1)`**, **`Bun (c=4, 4×M/M/1 song song)`**, và **`Java Loom (c=4, M/M/4 chia sẻ FIFO chung)`** (loại bỏ cấu hình `c=8`).

---

## Phần I — Bảng Đối Chiếu Khắc Phục Lỗi Examiner (P0 / P1 / P2)

| Mức độ | Vấn đề Examiner chỉ ra | Hiện trạng sau sửa & vị trí mã nguồn |
|---|---|---|
| **P0** | **`io_slots` không được kiểm tra, thiếu `io_fifo`** (Repro #1) | Triển khai `_acquire_io`, `_release_io` và `self.io_queue: deque` trong [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py); kiểm chứng cả deterministic `io_slots=1` và thí nghiệm `TH1b` (`c_IO=1`). |
| **P0** | **Tách bạch cấu hình hàng đợi công bằng (`4×M/M/1` vs `M/M/4`)** | [bun_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/bun_simulator.py) mô hình hóa `4` worker `M/M/1` độc lập với queue riêng; [loom_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/loom_simulator.py) mô hình hóa `M/M/4` shared FIFO (`c=4`); kiểm chứng parity tuyệt đối khi cùng `c=1` và đo trực tiếp độ chênh ghép cặp tại [result_bun_4xmm1_vs_loom_mm4.csv](file:///e:/File/hoc/BK/261-PE/BTL/output/result_bun_4xmm1_vs_loom_mm4.csv). |
| **P0** | **Engine chưa dùng `asyncio` coroutine thật** | Viết lại [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py) dùng `asyncio.create_task`, `asyncio.Future`, `asyncio.gather` theo đồng hồ ảo `PriorityQueue` (`LadderQueue`); giữ nguyên `bkitevsim` theo bản `HEAD`; dùng đủ `SimEventType` với kiểm tra đơn điệu timestamp. |
| **P1** | **Đồng bộ `until_time`, `WARMUP_END`, `N_left` & Little's Law** (Repro #2) | Chuẩn hóa khung đo `[20s, 120s]` (`T_meas = 100s`), reset tích phân tại `WARMUP_END`, đóng tích phân tại `until_time` và ghi nhận `n_left`. Chỉ áp dụng Little's Law cho vùng ổn định ($\rho < 1$). |
| **P1/P2** | **Trùng seed theo `λ`, thiếu 95% CI, P95/P99 & biểu đồ** | Dùng `WorkloadGenerator.derive_seed()` ở [generator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/workload/generator.py), tổng hợp 5 seeds với Student-$t$ 95% CI & nearest-rank `P95/P99` ở [metrics.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/analytics/metrics.py), cập nhật đủ các đường/cột trên 3 đồ thị trong `output/` và kiểm định 5 Gates ở [verify_validation.py](file:///e:/File/hoc/BK/261-PE/BTL/verify_validation.py). |

---

## Phần II — Checklist Bàn Giao Cho Nhóm Design (`PE_Design.pdf`)

- [ ] **Thống nhất 3 mô hình non-blocking trong báo cáo:** `Node.js (c=1, M/M/1)`, `Bun (c=4, 4×M/M/1 độc lập)`, `Java Loom (c=4, M/M/4 chia sẻ FIFO chung)` — loại bỏ `c=8`.
- [ ] **Thống nhất I/O & tải TH3:** Ghi rõ `c_IO = 1000` (xấp xỉ $M/M/\infty$) và bảng kiểm chứng `c_IO = 1` từ `output/result_th1_bounded_io.csv`; thống nhất `TH3 λ ∈ {10, 25, 40, 70, 90}` với `cpu_pre = 1 ms, cpu_post = 1 ms` cho request I/O.
- [ ] **Cập nhật bảng số liệu mới (5 seeds ± 95% CI):** Dùng `result_th1.csv`, `result_th1_bounded_io.csv`, `result_th2.csv` (`λ=10..100`), `result_th3.csv`, và `result_bun_4xmm1_vs_loom_mm4.csv`; sửa lại lỗi đảo ngược cột `E[n] lý thuyết` / `E[n] mô phỏng` tại Table 8; chỉ kiểm tra Little's Law khi $\rho < 1$.
- [ ] **Thay 3 hình Chương 5:** `output/figure_5_2_a_th1_io.png`, `output/figure_5_2_b_th2_cpu.png`, `output/figure_5_2_c_th3_mixed.png`.
