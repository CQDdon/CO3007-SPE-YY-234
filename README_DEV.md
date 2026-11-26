# HƯỚNG DẪN KỸ THUẬT & TÀI LIỆU VẬN HÀNH HỆ THỐNG MÔ PHỎNG (DEV 1)
**Môn học:** Đánh giá hiệu năng hệ thống (CO3007) - HK261 - Trường ĐH Bách Khoa ĐHQG-HCM  
**Đề tài:** Mô phỏng sự kiện rời rạc (Discrete-Event Simulation) so sánh hiệu năng Node.js, Bun và Java Spring Loom  
**Người thực hiện:** Developer 1  
**Người bàn giao:** Developer 2 (Phụ trách trực quan hóa và viết báo cáo phân tích)

---

## 1. TỔNG QUAN HỆ THỐNG & CẤU TRÚC MÃ NGUỒN

Hệ thống được thiết kế theo kiến trúc chuẩn phần mềm khoa học, tuân thủ phương pháp luận 10 bước của Raj Jain và tài liệu thiết kế pha 1 (`Design.docx.md`).

```
E:\File\hoc\BK\261-PE\BTL\
│
├── run_simulation.py               # Entrypoint chính để chạy toàn bộ 3 kịch bản mô phỏng
├── verify_validation.py            # Script kiểm chứng tự động định luật Little & lý thuyết hàng đợi
├── README_DEV.md                   # Tài liệu hướng dẫn này
│
├── output/                         # Thư mục chứa kết quả CSV và đồ thị chất lượng cao
│   ├── result_th1.csv              # Dữ liệu kịch bản TH1 (100% I/O)
│   ├── result_th2.csv              # Dữ liệu kịch bản TH2 (100% CPU)
│   ├── result_th3.csv              # Dữ liệu kịch bản TH3 (80% I/O + 20% CPU)
│   ├── figure_5_2_a_io_response_time.png            # Đồ thị Hình 5.2.a (Line chart E[r] vs lambda)
│   ├── figure_5_2_b_cpu_throughput_bottleneck.png   # Đồ thị Hình 5.2.b (Throughput & Bottleneck)
│   └── figure_5_2_c_io_p95_p99_comparison.png       # Đồ thị Hình 5.2.c (Bar chart P95, P99 I/O)
│
└── hk261_spe_BKsyspeEvsim/         # Core framework BkitTEvSim của môn học
    ├── bkitevsim/
    │   ├── queues/
    │   │   ├── ladder_queue.py     # ĐÃ SỬA LỖI MODULO WRAP-AROUND & DEAD CODE
    │   │   └── priority_queue.py   # ĐÃ SỬA LỖI ĐỘ ƯU TIÊN VÀ HYBRID DISPATCH
    │   └── core/                   # Event, LogicalProcess, Simulation engine
    │
    ├── tests/
    │   └── test_queues.py          # Unit test kiểm tra độ chính xác hàng đợi sau khi sửa bug
    │
    ├── spe_simulator/              # Bộ mô phỏng miền bài toán CO3007
    │   ├── models/
    │   │   ├── request.py          # Lớp Request, RequestType, RequestState
    │   │   └── event_types.py      # Định nghĩa các SimEventType
    │   ├── engine/
    │   │   ├── base_simulator.py   # Máy trạng thái DES, tích phân liên tục N(t), U(t)
    │   │   ├── node_simulator.py   # Mô hình Node.js (c_cpu = 1)
    │   │   ├── bun_simulator.py    # Mô hình Bun (c_cpu = 4)
    │   │   └── loom_simulator.py   # Mô hình Java Loom (c_cpu = 4 hoặc 8)
    │   ├── workload/
    │   │   └── generator.py        # Sinh tiến trình Poisson, phân phối mũ, reproducible seed
    │   └── analytics/
    │       └── metrics.py          # Tính E[r], E[w], X, P95, P99, U, kiểm chứng Định luật Little
    │
    └── run_experiments.py          # Runner chi tiết bên trong package
```

---

## 2. CHI TIẾT BUG ĐÃ SỬA TRONG FRAMEWORK `bkitevsim`

### 2.1. Bug Modulo Wrap-Around trong `LadderQueue`
- **File:** `hk261_spe_BKsyspeEvsim/bkitevsim/queues/ladder_queue.py`
- **Hiện tượng:** Tại dòng 72 trước đây:
  ```python
  return int(timestamp / self.bucket_width) % self.num_buckets
  ```
  Khi thời gian mô phỏng vượt quá $1024 \times \text{bucket\_width}$ (ví dụ $t = 1030.0$ với bucket width 1.0):
  $\text{bucket\_index} = 1030 \pmod{1024} = 6$.
  Trong khi một sự kiện khác tại $t = 50.0$ có bucket index là $50$. Do cấu trúc `_min_bucket_idx` chọn bucket có chỉ số nhỏ nhất, sự kiện ở mốc tương lai $1030.0$ bị lấy ra thực thi **trước** sự kiện hiện tại $50.0$, làm đảo lộn hoàn toàn dòng thời gian ảo (causality inversion).
- **Cách khắc phục:**
  Do `_buckets` được tổ chức dưới dạng `defaultdict(list)` (bảng băm) và `_bucket_boundaries` duy trì danh sách chỉ số bucket đã sắp xếp bằng `bisect`, việc bỏ phép modulo:
  ```python
  return int(timestamp / self.bucket_width)
  ```
  giúp chỉ số bucket đơn điệu tăng theo thời gian ảo, hoạt động chính xác với mọi mốc thời gian từ $0$ đến vô cực mà không bị tràn vòng.
- **Loại bỏ Dead Code:** Loại bỏ khối mã sau `return None` tại các dòng 247-255 trong hàm `peek_timestamp()`.

### 2.2. Bug Wrapper trong `PriorityQueue`
- **File:** `hk261_spe_BKsyspeEvsim/bkitevsim/queues/priority_queue.py`
- **Hiện tượng:** Trước đây `pop()` và `peek()` luôn ưu tiên rút hết từ `_queue` (chứa `Event`) trước khi đụng vào `_heap` (fallback cho các đối tượng khác), gây đảo lộn thứ tự ưu tiên nếu cả hai loại đối tượng cùng tồn tại.
- **Cách khắc phục:** Cập nhật so sánh chéo `peek_timestamp()` của `_queue` và giá trị ưu tiên nhỏ nhất trong `_heap` để luôn chọn chính xác phần tử có độ ưu tiên cao nhất toàn cục.

---

## 3. CÁC KỊCH BẢN THÍ NGHIỆM ĐÃ THỰC THI (TH1, TH2, TH3)

### Kịch bản TH1: 100% I/O-Bound
- **Thiết lập:** $\mu_{IO} = 50\text{ req/s}$ ($T_{IO} = 20\text{ ms}$), $\lambda \in \{10, 25, 40\}\text{ req/s}$. Kênh I/O non-blocking đồng thời ($c=1000$).
- **Kết quả mô phỏng:**
  - $E[r] \approx 19.954\text{ ms}$ (lý thuyết: $20.000\text{ ms}$).
  - $E[w] = 0.000\text{ ms}$ (không phát sinh hàng đợi chờ kênh I/O).
  - Định luật Little: $E[n]_{\text{meas}} \approx \lambda \cdot E[r]$ với sai số $< 0.44\%$.
  - Cả 3 runtime (Node.js, Bun, Loom) thể hiện hiệu năng tương đương nhau do không bị nghẽn CPU.

### Kịch bản TH2: 100% CPU-Bound
- **Thiết lập:** $\mu_{CPU} = 20\text{ req/s}$ ($T_{CPU} = 50\text{ ms}$), $\lambda \in \{10, 20, 40, 80, 100\}\text{ req/s}$.
- **Kết quả mô phỏng:**
  - **Node.js (1 worker, dung năng $20\text{ req/s}$):**
    - Tại $\lambda = 10\text{ req/s}$: Hệ thống ổn định ($U = 49.7\% \approx 50\%$, $E[r] = 94.17\text{ ms} \approx 100\text{ ms}$ theo mô hình $M/M/1$).
    - Tại $\lambda = 20\text{ req/s}$: Tiệm cận bão hòa ($U = 98.6\%$, $E[r] = 1455\text{ ms}$).
    - Tại $\lambda \ge 40\text{ req/s}$: Quá tải trầm trọng ($U = 100\%$), Throughput bị chặn cứng tại công suất phục vụ $20.04\text{ req/s}$, hàng đợi tích lũy tuyến tính khiến $E[r]$ tăng vọt lên hàng chục giây.
  - **Bun & Loom (4 workers, dung năng $80\text{ req/s}$):**
    - Tại $\lambda = 10, 20, 40\text{ req/s}$: Hoạt động ổn định ($E[r] \approx 50 - 53\text{ ms}$, Throughput = $\lambda$).
    - Tại $\lambda = 80\text{ req/s}$: Bão hòa ($U = 98.6\%$).
    - Tại $\lambda = 100\text{ req/s}$: Throughput bị chặn cứng ở mức $79.83\text{ req/s}$.
  - **Java Loom (8 workers, dung năng $160\text{ req/s}$):**
    - Duy trì $E[r] \approx 50 - 52\text{ ms}$ xuyên suốt toàn bộ dải tải đến $100\text{ req/s}$ mà không bị nghẽn.

### Kịch bản TH3: 80% I/O + 20% CPU (Head-of-Line Blocking)
- **Thiết lập:** $\mu_{IO} = 50\text{ req/s}$, $\mu_{CPU} = 20\text{ req/s}$, $\lambda \in \{10, 25, 40, 70, 90\}\text{ req/s}$.
- **Phát hiện quan trọng:** Minh chứng cơ chế nghẽn đầu hàng (Head-of-Line Blocking) trên đơn luồng Node.js:
  - Khi tác vụ CPU (chiếm ~50ms) thực thi trên Event Loop đơn luồng của Node.js, luồng bị chặn hoàn toàn. Các tác vụ I/O dù đã hoàn thành xử lý mạng vẫn phải xếp hàng chờ CPU rảnh để thực thi hàm callback kết thúc.
  - Hậu quả: Độ trễ đuôi (Tail Latency P95, P99) của tác vụ I/O trên Node.js tăng vọt:
    - Tại $\lambda = 10\text{ req/s}$: I/O P99 của Node là $165.98\text{ ms}$ (gấp $1.8\times$ so với $90.51\text{ ms}$ của Bun/Loom).
    - Tại $\lambda = 40\text{ req/s}$: I/O P99 của Node là $344.29\text{ ms}$ (gấp $3.8\times$).
    - Tại $\lambda = 90\text{ req/s}$: I/O P99 của Node lên tới $1540.59\text{ ms}$ (gấp $16.8\times$ so với $91.84\text{ ms}$ của Bun/Loom)!
  - Trong khi đó, Bun ($c=4$) và Java Loom ($c=4$) vẫn duy trì I/O P99 ở mức $\approx 91\text{ ms}$ vì luôn có các worker luồng khác sẵn sàng tiếp nhận callback I/O.

---

## 4. HƯỚNG DẪN CHẠY VÀ KIỂM CHỨNG (COMMAND LINE)

### 4.1. Chạy Unit Test kiểm tra hàng đợi
```powershell
python hk261_spe_BKsyspeEvsim/tests/test_queues.py
```
*Kết quả kỳ vọng:* 4 tests passed (test modulo wrap-around, test peek timestamp, test priority queue, test hybrid dispatch).

### 4.2. Chạy toàn bộ 3 kịch bản mô phỏng
```powershell
python run_simulation.py
```
*Tùy chọn nâng cao:*
- `--n_requests 5000`: Tăng số lượng request mô phỏng mỗi lần chạy.
- `--seed 42`: Đổi seed ngẫu nhiên nếu cần kiểm tra tính vững chắc thống kê.

### 4.3. Chạy script kiểm chứng định luật Little & lý thuyết hàng đợi
```powershell
python verify_validation.py
```
*Kết quả kỳ vọng:* Tất cả các bài kiểm tra toán học (Little's Law, M/M/1, M/M/4, Saturation bounds, Head-of-line degradation) đều in nhãn `[PASS]`.

---

## 5. DỮ LIỆU BÀN GIAO CHO DEVELOPER 2

Các tệp sau đã được tạo sẵn trong thư mục `output/`:
1. `output/result_th1.csv`: Bảng số liệu TH1 dùng để điền vào Bảng 5.1.a và 5.1.b của báo cáo.
2. `output/result_th2.csv`: Bảng số liệu TH2 dùng cho phân tích điểm nghẽn và công suất phục vụ.
3. `output/result_th3.csv`: Bảng số liệu TH3 dùng để phân tích so sánh độ trễ P95, P99 của task I/O và task CPU.
4. `output/figure_5_2_a_io_response_time.png`: Hình 5.2.a (Line chart biểu diễn $E[r]$ theo $\lambda$).
5. `output/figure_5_2_b_cpu_throughput_bottleneck.png`: Hình 5.2.b (Biểu đồ thông lượng và độ trễ nút thắt cổ chai).
6. `output/figure_5_2_c_io_p95_p99_comparison.png`: Hình 5.2.c (Grouped bar chart đối chiếu P95 & P99 của riêng tác vụ I/O giữa TH1 và TH3).
