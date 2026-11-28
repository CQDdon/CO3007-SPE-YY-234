# Báo Cáo Triển Khai Khắc Phục, Tự Phản Biện & Đối Chiếu Examiner (CO3007 SPE)

Tài liệu này tổng hợp toàn bộ chỉnh sửa kỹ thuật đã triển khai để xử lý triệt để các phát hiện **P0 / P1 / P2** từ [Examiner_Review.pdf](file:///e:/File/hoc/BK/261-PE/BTL/Examiner_Review.pdf) và [VALIDATION_AUDIT_REPORT.md](file:///e:/File/hoc/BK/261-PE/BTL/VALIDATION_AUDIT_REPORT.md), kết quả kiểm chứng định lượng thu được sau chỉnh sửa, phần **tự phản biện mã nguồn & giả định**, và danh mục việc còn lại cho nhóm Design (`PE_Design.pdf`).

---

## Phần I — Bảng Đối Chiếu Khắc Phục Toàn Bộ Lỗi Examiner (P0 / P1 / P2)

| Mức độ | Vấn đề Examiner chỉ ra | Hiện trạng sau sửa & vị trí mã nguồn | Kết quả kiểm chứng |
|---|---|---|---|
| **P0** | **`io_slots` không được kiểm tra, thiếu `io_fifo`** (Repro #1: 2 request 1s với `io_slots=1` chạy song song thay vì xếp hàng) | Triển khai `_acquire_io`, `_release_io` và `self.io_queue: deque` trong [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py#L239-L270). Bổ sung tích phân `area_io_busy`, `area_io_queue` và cột `io_utilization`, `mean_wait_io_ms`, `avg_io_queue_len`. | Unit test `test_io_slots_bounded_fifo_queueing`: finish `1.0s / 2.0s`, `wait_io = [0.0, 0.9]s`, `U_IO = 1.0`. Thí nghiệm `TH1b (c_IO=1)` 10 seeds khớp M/M/1: sai số `E[r]` `0.13%–1.16%`. |
| **P0** | **Trộn 2 nhân tố nhân quả (`c` vs `nhả/giữ CPU khi I/O`) & không chứng minh công bằng ở `c=1`** (Appendix A) | Thêm tham số `yield_on_io: bool` trong [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py#L300-L342) và mở cấu hình `cpu_slots`, `yield_on_io` ở [node_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/node_simulator.py), [bun_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/bun_simulator.py), [loom_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/loom_simulator.py). Tách riêng `cpu_utilization` (chiếm giữ worker) và `core_utilization` (CPU thực sự tính toán). | Unit test Appendix A: `yield=True` cho `A=52ms, B=10ms`; `yield=False` cho `A=52ms, B=60ms`. Gate 4 ở `λ=70`: `Node(c=1) = Bun(c=1) = Loom(c=1) = 360.1885ms` (parity tuyệt đối); `Blocking(c=1)` nghẽn `U_wk=1.000, U_core=0.401, N_left=4026` vs `Async(c=1)` `N_left=44`. Sinh [result_factor_isolation.csv](file:///e:/File/hoc/BK/261-PE/BTL/output/result_factor_isolation.csv) & [figure_factor_isolation.png](file:///e:/File/hoc/BK/261-PE/BTL/output/figure_factor_isolation.png). |
| **P0** | **Engine chỉ dùng callback đồng bộ, không chạy `asyncio` coroutine** (`SimEventType` thừa enum) | Viết lại [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py#L180-L490) dùng `asyncio.create_task(_process_request)`, `asyncio.Future`, `asyncio.gather` điều phối **100% theo đồng hồ ảo** qua `PriorityQueue` (`LadderQueue`), không gọi `time.sleep` hay `asyncio.sleep(delay)`. Khôi phục [ladder_queue.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/bkitevsim/queues/ladder_queue.py) nguyên bản `HEAD`; dùng toàn bộ 7 thành viên `SimEventType` trong [event_types.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/models/event_types.py) với kiểm tra đơn điệu timestamp. | `git diff hk261_spe_BKsyspeEvsim/bkitevsim` rỗng; `test_appendix_a` xác nhận đủ 6 event request và thứ tự timestamp không giảm; `test_warmup_reset` xác nhận `WARMUP_END`. |
| **P1** | **Không đồng bộ `until_time` (`T_đo`), `N_left`, và lệch cửa sổ warm-up trong Little's Law** (Repro #2: `sim_end_time` dừng ở `0.1s` thay vì `5.0s`) | Chuẩn hóa khung đo cố định `[WARMUP_TIME_S=20.0, UNTIL_TIME_S=120.0]` (`T_meas=100s`). Sự kiện `WARMUP_END` reset toàn bộ tích phân và `window_completed_requests` tại `t=20s`; `until_time` đóng tích phân tại cutoff và chụp `n_left` các request chưa xong ở [base_simulator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py#L417-L474) và [metrics.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/analytics/metrics.py#L131-L256). Dùng `collections.deque` $O(1)$ cho hàng đợi. | Repro #2 (`until_time=5.0`): `sim_end_time = 5.0`, `area_cpu_busy = 5.0`, `area_requests = 9.9`, `U_CPU = 1.0`, `n_left = 2`, `total_completed = 0`. Gate 3: sai số Little's Law trên toàn bộ 8 cấu hình ổn định đạt **`0.00%–0.27%`**. |
| **P1/P2** | **Trùng chuỗi ngẫu nhiên giữa các `λ` (`seed=42`), thiếu `CI 95%`, công thức `P95/P99`, `verify_validation.py` yếu, thiếu đường/cột trên Hình 5.2.b & 5.2.c** | Tách stream RNG độc lập qua `WorkloadGenerator.derive_seed()` tại [generator.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/workload/generator.py#L22-L37) đồng thời clone CRN giữa các mô hình; chạy 5 seeds (`42..46`) với Student-$t$ 95% CI trong [metrics.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/analytics/metrics.py#L258-L302); cài `nearest_rank_percentile` $P_p = x_{(\lceil pN/100\rceil)}$. Bổ sung đầy đủ đường `Java Loom (c=8)` và `c=4` trên Hình 5.2.b/5.2.c tại [run_experiments.py](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/run_experiments.py#L258-L413); tách riêng `io_req_p99_ms`. Viết lại [verify_validation.py](file:///e:/File/hoc/BK/261-PE/BTL/verify_validation.py) với 5 Gates nghiêm ngặt. | Gate 1–5 đều `PASS` với mã thoát `0` (Gate 2 kiểm chứng hội tụ giải tích `M/M/∞`, `M/M/1`, `M/M/4`, `M/M/8` đạt sai số `0.09%–1.82%`). Ảnh đồ thị đã được kiểm tra trực quan. |

---

## Phần II — Kết Quả Kiểm Định & Số Liệu Nổi Bật Sau Sửa

Toàn bộ kết quả dưới đây trích xuất trực tiếp từ lần chạy sau cùng của [verify_validation.py](file:///e:/File/hoc/BK/261-PE/BTL/verify_validation.py) (`exit code 0`) và các file CSV trong [output/](file:///e:/File/hoc/BK/261-PE/BTL/output):

1. **Gate 1 (Unit & Repro Invariants):** `10/10` tests pass (`4` queue tests + `6` simulator invariant tests trong `0.016s`).
2. **Gate 2 (Hội tụ giải tích `E[r]` & `E[w]` & `U`):**
   - **TH1a (`M/M/∞`, `c_IO=1000`, 5 seeds):** `λ = 10, 25, 40` cho `E[r] = 19.635, 20.194, 19.842 ms` vs `20.000 ms` (sai số `0.79%–1.82%`, `E[w] = 0.0000 ms`).
   - **TH1b (`M/M/1`, `c_IO=1`, 10 seeds gộp trong Gate 2b):** `λ = 10, 25, 40` ($\rho = 0.2, 0.5, 0.8$) cho `E[r] = 24.81, 39.54, 100.13 ms` vs lý thuyết `25.00, 40.00, 100.00 ms` (sai số **`0.13%–1.16%`**).
   - **TH2 (`M/M/1`, `M/M/4`, `M/M/8`, 15 seeds gộp trong Gate 2c):** tất cả 8 điểm ổn định ($\rho < 1$) cho sai số `E[r]` **`0.09%–1.48%`** (`c=1 λ=10`: `101.19` vs `100.00ms`; `c=4 λ=40`: `53.82` vs `54.35ms`; `c=8 λ=100`: `52.85` vs `52.79ms`; `c=8 λ=140`: `80.55` vs `81.77ms`).
3. **Gate 3 (Định luật Little & Quá tải):**
   - **Ổn định ($\rho < 1$):** cả 8 tổ hợp `TH1 / TH2 / TH3` có sai số `|E[n]_meas - X·E[r]|` từ **`0.00%` đến `0.27%`**.
   - **Quá tải ($\rho > 1$):** tách khỏi kiểm tra Little's Law dừng và xác nhận bão hòa `U_worker ≈ 1.000`, `Throughput X` chặn tại công suất `c·μ`, và tồn đọng `N_left > 0` (`TH2 c=1 λ=40`: `N_left = 2395.0`; `TH2 c=4 λ=100`: `N_left = 2408.6`; `TH3 c=1 λ=90`: `N_left = 1001.4`; `TH3 Blocking c=1 λ=70`: `N_left = 4017.8`).
4. **TH3 Tail Latency tách riêng tác vụ I/O (`result_th3.csv`, 5 seeds):**
   - `Node.js (c=1)` tại `λ = 10..90`: `io_req_p99_ms` tăng vọt **`189.10 → 304.98 → 465.07 → 1251.47 → 13011.06 ms`** (do yêu cầu I/O phải chờ hàng đợi CPU ở cả 2 pha `cpu_pre` và `cpu_post`).
   - `Bun (c=4)` & `Java Loom (c=4/8)` tại `λ = 10..90`: `io_req_p99_ms` giữ ổn định quanh **`91.81 – 96.26 ms`**, bám sát đường chuẩn TH1 thuần I/O (`91.4 ms`).

---

## Phần III — Tự Phản Biện & Giới Hạn Minh Bạch (Self-Critique)

1. **Giữ nguyên code mẫu `bkitevsim` (`LadderQueue`):** Trong quá trình nâng cấp, từng phát hiện `LadderQueue._bucket_boundaries` bị O(N·K) nếu nạp cùng lúc ~20.000 event của horizon 140s ở `t=0`. Thay vì sửa đổi cấu trúc nội bộ `bkitevsim`, đã xử lý bằng cơ chế nạp arrival tuần tự (`_pump_stream_arrival()`) ngay trong [BaseSimulator](file:///e:/File/hoc/BK/261-PE/BTL/hk261_spe_BKsyspeEvsim/spe_simulator/engine/base_simulator.py#L132-L152) và khôi phục `ladder_queue.py` về nguyên bản `HEAD` (xác minh `git diff hk261_spe_BKsyspeEvsim/bkitevsim` trống hoàn toàn).
2. **Tương đương thuật toán giữa `Bun (c=4)` và `Java Loom (c=4)` ở tầng hàng đợi:** Trên cùng `(c=4, yield_on_io=True)`, `Bun (c=4)` và `Java Loom (c=4)` cho kết quả trùng nhau từng chữ số vì bộ mô phỏng hàng đợi thuần túy không gán tham số ngoại suy chưa đo đạc (như chi phí GC pause hay work-stealing). Lợi thế hiệu năng trong mô hình được lý giải minh bạch từ **hai yếu tố tách biệt**: (i) cơ chế nhường worker khi chờ I/O (`yield_on_io=True` vs blocking thread `False`), và (ii) quy mô pool `c = 4` hoặc `c = 8`.
3. **Biến thiên Monte Carlo hữu hạn ở cấu hình tải trung bình ít hạt giống:** Ở `TH2 c=1, λ=10` ($\rho=0.5$, 5 seeds × 100s = 5.000 request trong `result_th2.csv`), trung bình mẫu là `105.67 ± 15.20 ms` (vẫn bao phủ giá trị giải tích `100.00 ms` trong khoảng tin cậy 95%). Do đó Gate 2b/2c dùng 10–15 seeds gộp để kiểm chứng tính hội tụ tiệm cận (`< 1.5%`) mà không nới lỏng ngưỡng kiểm định (`< 5%`).
4. **Tính tương thích khi đóng băng trạng thái lúc cutoff:** Đã thêm cờ `self._shutting_down` khi hủy các `asyncio.Task` đang ngủ ở mốc `until_time` để `_release_cpu`/`_release_io` không làm xáo trộn danh sách slot đang giữ tại thời điểm cắt.
5. **Tài liệu thiết kế `PE_Design.pdf` nằm ngoài workspace này:** Các file `.csv` và `.png` trong `output/` đã sẵn sàng, nhưng file báo cáo Word/PDF của Dev 2 chưa nằm trong thư mục repo để cập nhật trực tiếp.

---

## Phần IV — Checklist Bàn Giao Cho Nhóm Design (`PE_Design.pdf`)

Design cần cập nhật các mục sau trong `PE_Design.pdf` dựa trên số liệu mới tại `output/`:

- [ ] **Thống nhất mô tả Event Loop & mô hình I/O:** Ghi rõ `c_IO = 1000` (xấp xỉ $M/M/\infty$ khi $L_{IO} \ll 1000$) cho các thí nghiệm chính và bổ sung phụ mục/bảng kiểm chứng `c_IO = 1` từ `output/result_th1_bounded_io.csv`.
- [ ] **Thống nhất tải `λ` & overhead TH3:** Ghi đồng bộ `TH3 λ ∈ {10, 25, 40, 70, 90}` ở cả Table 3, Table 5, Table 9 và quy ước đối xứng `cpu_pre = 1 ms, cpu_post = 1 ms` cho tác vụ I/O trong TH3 (`0.8×2ms + 0.2×50ms = 11.6ms CPU/req`, ngưỡng bão hòa $c=1$ ở ~`86.2 req/s`).
- [ ] **Cập nhật các bảng số liệu theo dữ liệu 5 seeds mới (`± CI 95%`):**
  - [ ] Dùng `output/result_th1.csv` cho TH1a và `output/result_th1_bounded_io.csv` cho TH1b.
  - [ ] Dùng `output/result_th2.csv` cho TH2 (`λ=10..140`), **sửa lại lỗi đảo ngược 2 cột `E[n] lý thuyết` và `E[n] mô phỏng` tại Table 8**.
  - [ ] Bổ sung cột `N_left`, `U_worker` vs `U_core`, và chỉ kiểm tra **Định luật Little trên các điểm ổn định ($\rho < 1$)**; loại bỏ việc áp dụng Little's Law dừng cho `Node.js` quá tải ở `TH2 λ ≥ 20` và `TH3 λ = 90`.
- [ ] **Thay toàn bộ đồ thị Chương 5 bằng 4 hình mới:**
  - [ ] Hình 5.2.a → `output/figure_5_2_a_th1_io.png`
  - [ ] Hình 5.2.b → `output/figure_5_2_b_th2_cpu.png` (đã hiển thị đủ `Java Loom c=8`, `Java Loom c=4`, `Bun c=4`, `Node c=1` và đường công suất `20/80/160`)
  - [ ] Hình 5.2.c → `output/figure_5_2_c_th3_mixed.png` (đã đặt cạnh đủ 4 cấu hình cho cả Mean `E[r]` và `IO_BOUND P99` so với baseline TH1 `91.4 ms`)
  - [ ] Bổ sung phần phân tách 2 nhân tố nhân quả (`c` vs `yield_on_io`) dùng `output/result_factor_isolation.csv` và `output/figure_factor_isolation.png`.
- [ ] **Cập nhật mô tả cài đặt thực thi:** Mô tả rõ `BaseSimulator` sử dụng Python `asyncio` coroutines điều phối bằng `PriorityQueue` (`LadderQueue`) theo **thời gian ảo**, cộng với 5 Gates V&V trong `verify_validation.py`.
