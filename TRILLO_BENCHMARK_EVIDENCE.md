# BÁO CÁO KIỂM CHỨNG & PHẢN BIỆN BÀI BENCHMARK ĐỐI CHỨNG (FRANCISCO TRILLO)

**Mục đích tài liệu:** Cung cấp toàn bộ bằng chứng thực nghiệm (trích xuất trực tiếp từ mã nguồn và file kết quả thô) phục vụ **Examiner kiểm chứng (Phase 3)** và đối chiếu khoa học trong **Mục 6** của đồ án môn **Đánh giá hiệu năng hệ thống (CO3007 - HK261)**.

* **Bài viết đối chứng:** *"In Defense of Java Spring Boot and Node.js: What My Benchmarks Really Reveal About Enterprise Performance"* — Francisco Trillo López (Medium, 21/09/2025)
  * Link: https://medium.com/@fr.trillo7/java-vs-node-js-vs-bun-spring-boot-nestjs-9a84db4fe5aa
* **Mã nguồn đối chứng:** `Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark`
  * Link: https://github.com/Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark

---

## 1. BẢNG TỔNG HỢP CÁC LỖI PHƯƠNG PHÁP LUẬN SPE (THEO CHUẨN CO3007 / RAJ JAIN)

| STT | Nhóm lỗi theo quy trình 10 bước Raj Jain & Lý thuyết hàng đợi | Bằng chứng cụ thể trong repo của Trillo | Tác động làm sai lệch kết luận |
| :---: | :--- | :--- | :--- |
| **1** | **Bước 2 & 3 (Outcomes & Metrics):**<br/>Đo nhầm *Error Throughput* (404/500) thay vì *Goodput* | `result_nodejs_fair.txt`: **5,231,877 / 5,231,877** request là `Non-2xx or 3xx` (**100% lỗi 404**).<br/>`result_realistic_bun.txt`: **96.0%** lỗi HTTP 500. | Con số giật tít **"87,047 RPS (nhanh hơn Java 196x)"** thực chất đo tốc độ trả trang `404 Not Found`; **"25,345 RPS"** trên Bun là đo tốc độ fail-fast HTTP 500. |
| **2** | **Bước 1 (System Boundaries):**<br/>Ranh giới SUT bị rò rỉ ra Internet | `EnterpriseService.java` (dòng 220–221) & `enterprise-nodejs-server.js` (dòng 239–240) gọi `https://httpbin.org/delay/1`. | Độ trễ mạng Internet & rate-limit ngoài tầm kiểm soát phá vỡ tính lặp lại (*Repeatability*) của thí nghiệm. |
| **3** | **Bước 4 & 5 (Parameters & Study Factors):**<br/>Không cô lập biến khảo sát (*Confounding Variables*) | Lệch số core CPU (1 core vs 8 cores), `logger: true` bật ở Node nhưng tắt ở Bun, `new ObjectMapper()` mỗi request ở Java, stub JSON ở `run_fair_enterprise_benchmark.sh`. | Không thể quy kết chênh lệch hiệu năng là do cơ chế bất đồng bộ (Event Loop vs Virtual Threads) khi nhiều tham số hệ thống khác nhau đồng thời. |
| **4** | **Lý thuyết Mạng hàng đợi (Queuing Network):**<br/>Đọc sai nút thắt cổ chai (*Bottleneck*) | `application.yml` (dòng 15): `hikari.maximum-pool-size: 50` dưới 2.000 kết nối; `clustered-server.js` dùng 8 SQLite `:memory:` tách rời & fire-and-forget `setTimeout`. | Gán nhầm nguyên nhân nghẽn `444–507 RPS` cho "Virtual Thread coordination overhead" thay vì nút thắt thực tại trạm **DB Connection Pool ($c_{DB}=50$)**. |
| **5** | **Bước 3 (Select Metrics):**<br/>Chỉ nhìn Mean (`Avg`), bỏ qua Tail Latency ($P95, P99$) | Các bảng trong `README.md` và `BENCHMARK_RESULTS.md` bỏ qua $P95, P99$ và tỷ lệ timeout. | Che giấu sự bùng nổ độ trễ đuôi (`Max = 10.00s`, `Stdev = 1.71s`, `1,059 timeouts` ở `result_enterprise_spring_vt_on.txt`). |
| **6** | **Bước 7 & 8 (Workload & Design):**<br/>Closed-loop *Coordinated Omission* & thiếu kiểm soát *Warm-up/Steady State* | Dùng `wrk` (`-c1500` / `-c2000`) closed-loop; `PiCalculationJava.java` chỉ warmup 10 lần và chạy $N=1$ không dùng JMH; `pi_request.lua` kích hoạt `warmupJIT()` bên trong endpoint đo. | Server tắc làm client giảm nhịp gửi tải; microbenchmark CPU không loại bỏ nhiễu JIT warmup và không có khoảng tin cậy thống kê. |
| **7** | **Bước 9 & 10 + Verification/Validation:**<br/>Thiếu kiểm chứng & tự mâu thuẫn dữ liệu | `curl -s` thiếu `-f` bỏ qua HTTP 404; số liệu phần cứng (M1/M2/M4, JDK 21/24) và kết quả $\pi$ tự đá nhau giữa các file `.md`. | Cùng 1 repo nhưng `README.md` cho thấy tại 1 tỷ vòng lặp **Java (545.30ms) nhanh hơn Node (1213.66ms) 2.2x**, mâu thuẫn với kết luận JS luôn thắng CPU. |

---

## 2. CHI TIẾT BẰNG CHỨNG TRÍCH TỪ MÃ NGUỒN & LOG THÔ CỦA TRILLO

### Bằng chứng 1: Con số "Node.js Cluster 87,047 RPS (nhanh hơn Java 196 lần)" là 100% lỗi HTTP 404

Trong bài viết Medium và `BENCHMARK_RESULTS.md` (dòng 41–44), Trillo công bố bảng **"Fair Comparison"**:
* **Node.js Cluster Mode:** `87,047 RPS`, Latency `35ms`
* **Java Virtual Threads:** `444 RPS`, Latency `1.72s`

**Kiểm tra chuỗi thực thi trong mã nguồn gốc:**
1. File script **`run_simple_fair_benchmark.sh` (dòng 65–76)** chạy server bằng lệnh `node clustered-server.js`, kiểm tra sức khỏe bằng `curl -s http://localhost:8080/enterprise/health` (lưu ý: `curl -s` **không có cờ `-f`**, nên HTTP 404 vẫn trả exit code `0`), rồi bắn `wrk` vào endpoint `/enterprise/process` và xuất ra `result_nodejs_fair.txt`:
   ```bash
   node clustered-server.js > /dev/null 2>&1 &
   ...
   if curl -s http://localhost:8080/enterprise/health > /dev/null; then
       run_test "Node.js Cluster (8 cores)" 8080 "result_nodejs_fair.txt"
   ```
2. Tuy nhiên, file **`clustered-server.js`** chỉ đăng ký đúng **2 route**:
   * Dòng 85: `fastify.post('/ingest', ...)`
   * Dòng 132: `fastify.get('/health', ...)`
   * **Hoàn toàn không tồn tại route `/enterprise/process` hay `/enterprise/health`.**
3. File kết quả thô **`result_nodejs_fair.txt`** lưu ngay trong repo ghi rõ:
   ```text
   Running 1m test @ http://localhost:8080/enterprise/process
     12 threads and 2000 connections
     Thread Stats   Avg      Stdev     Max   +/- Stdev
       Latency    35.19ms  124.93ms   2.69s    98.69%
       Req/Sec     7.31k     1.08k   18.92k    81.65%
     5231877 requests in 1.00m, 1.31GB read
     Non-2xx or 3xx responses: 5231877
   Requests/sec:  87047.71
   Transfer/sec:     22.33MB
   ```
   **Kết luận:** Toàn bộ **5.231.877 / 5.231.877 request (100%)** nhận mã lỗi 4xx (`404 Not Found`). Script tổng kết chỉ lọc dòng `Requests/sec:` và bỏ qua `Non-2xx or 3xx responses`, dẫn tới kết luận sai sự thật về năng lực xử lý Enterprise I/O của Node.js Cluster.

---

### Bằng chứng 2: Kết quả Realistic Business Logic ("Bun 25,345 RPS vs Java 4,161 RPS") có 91%–96% request lỗi HTTP 500

Trong `REALISTIC_ENTERPRISE_RESULTS.md` (dòng 60–67) và bài viết Medium, Trillo khẳng định ở tác vụ xử lý đơn hàng `/api/process-order`:
* **Bun Single Thread:** `25,345 RPS` (gấp 6.1x Java VT)
* **Node.js Cluster (8 cores):** `14,725 RPS` (gấp 3.5x Java VT)
* **Java Virtual Threads:** `4,161 RPS`

**Kiểm tra các file kết quả thô `result_realistic_*.txt` trong repo:**

| File kết quả thô trong repo | Tổng số request | `Non-2xx or 3xx responses` | Tỷ lệ lỗi HTTP | Lỗi Socket | RPS báo cáo |
| :--- | ---: | ---: | :---: | :--- | ---: |
| `result_realistic_bun.txt` | 1,522,341 | **1,461,415** | **96.0%** | 0 | 25,345.36 |
| `result_realistic_java_vt.txt` | 250,184 | **227,046** | **90.8%** | connect 1,376; read 539 | 4,161.39 |
| `result_realistic_java_traditional.txt` | 270,198 | **235,660** | **87.2%** | connect 1,118; read 3,121 | 4,497.81 |
| `result_realistic_nodejs.txt` | 371,443 | **311,202** | **83.8%** | read 948 | 6,185.86 |
| `result_realistic_nodejs_cluster.txt` | 884,285 | **502,192** | **56.8%** | 0 | 14,725.52 |

**Nguyên nhân gốc rễ trong code server:**
1. **`OrderService.java` (dòng 239)** và **`realistic-bun-server.ts` (dòng 452)** đều tạo khóa chính `PRIMARY KEY` cho bảng `orders` bằng:
   ```ts
   const orderId = Date.now() + Math.floor(Math.random() * 1000);
   ```
   ```java
   Long orderId = System.currentTimeMillis() + (long) (Math.random() * 1000);
   ```
   Khi tải đạt hàng ngàn request mỗi giây, các request rơi vào cùng 1 mili-giây liên tục sinh trùng `orderId`, ném lỗi **Primary Key Constraint Violation** và trả về **HTTP 500**.
2. Ngoài ra, **`validateBusinessRules`** (`OrderService.java` dòng 233–235; `realistic-bun-server.ts` dòng 446–448) ném Exception cho đơn hàng khu vực `EU` có `totalAmount > 1000.0`, khiến dữ liệu do `order_payload.lua` sinh ra càng làm tăng tỷ lệ HTTP 500.
3. Vì **96% request của Bun chết sớm ở tầng lỗi 500**, con số `25,345 RPS` không phải là Goodput nghiệp vụ thành công.

---

### Bằng chứng 3: Vi phạm ranh giới hệ thống (Gọi Internet `httpbin.org`) & Bất bình đẳng cấu hình

1. **Gọi API công cộng ngoài Internet trong bài đo local:**
   * Trong **`EnterpriseService.java` (dòng 220–233)** và **`enterprise-nodejs-server.js` (dòng 239–265)**, hàm `performExternalValidation` gọi trực tiếp `https://httpbin.org/delay/1` khi nhận 2.000 kết nối đồng thời từ `wrk`, chỉ rơi vào fallback sleep `100ms` khi request ra ngoài bị lỗi/timeout. Đây là vi phạm trực tiếp **Bước 1 (Xác lập ranh giới SUT)** trong quy trình Raj Jain.
2. **Bật Logging trên Node.js nhưng tắt trên Bun:**
   * **`enterprise-nodejs-server.js` (dòng 1)** khởi tạo `const fastify = require('fastify')({ logger: true });`, ép tiến trình Node.js ghi log JSON ra stdout trên mọi request, trong khi bản Bun không ghi log tương tự.
3. **Code stub trong kịch bản cân bằng đa nhân của Bun:**
   * Trong **`run_fair_enterprise_benchmark.sh` (dòng 189–202)**, để tạo 8 instance Bun đối chiếu với Java, tác giả sinh file `bun-enterprise-server-$i.ts` **bỏ qua toàn bộ thao tác DB, File I/O và HTTP** mà trả thẳng một JSON tĩnh (`risk_assessment: 42.5`, `processing_time_ms: Math.random() * 100`).
4. **Rác File I/O trong repo:**
   * Hàm `generateFileReport` ghi/đọc/xóa file `report_<uuid>.txt` trên đĩa thực; hàng trăm/nghìn file `report_*.txt` chưa dọn dẹp còn sót lại ngay trong lịch sử commit của repository.

---

### Bằng chứng 4: Bất đối xứng mạng hàng đợi (DB Pool vs `:memory:` SQLite) & Anti-pattern trong code Java

1. **Nghẽn tại Connection Pool (`HikariCP = 50`) trong mạng hàng đợi nối tiếp:**
   * File **`src/main/resources/application.yml` (dòng 14–17)** cấu hình `hikari.maximum-pool-size: 50` kết nối vào một cơ sở dữ liệu H2 dùng chung. Dưới tải 2.000 kết nối đồng thời ở `/enterprise/process`, tối đa chỉ 50 Virtual Thread giữ được DB connection tại một thời điểm; 1.950 request còn lại phải chờ ở trạm DB (cùng với tác vụ mạng/ngủ `100ms`), khiến độ trễ tăng lên `2.10s` (`1,059` timeouts trong `result_enterprise_spring_vt_on.txt`).
   * Tuy nhiên, khi chuyển từ Virtual Threads OFF (`result_enterprise_spring_vt_off.txt`: `152.24 RPS`, **`7,723` timeouts**) sang Virtual Threads ON (`507.02 RPS`, **`1,059` timeouts**), thông lượng vẫn tăng **3.33x** và giảm gần **86% số timeout** nhờ cơ chế unmount khi chờ I/O. Điểm nghẽn `444–507 RPS` nằm ở tài nguyên downstream hữu hạn ($c_{DB}=50$), không phải do "Virtual Thread thất bại".
2. **Bất đối xứng hoàn toàn ở `/ingest` (`clustered-server.js` vs `IngestService.java`):**
   * **`clustered-server.js` (dòng 49, 111–114):** Mỗi worker Node.js trong 8 worker tự tạo một DB `:memory:` tách rời (không khóa lẫn nhau) và gọi tác vụ nền `doBackgroundWork` (`setTimeout 50ms`) theo kiểu **fire-and-forget** (không `await` trước khi trả HTTP response).
   * **`IngestService.java` (dòng 36):** Khởi tạo **`new ObjectMapper().writeValueAsString(p)`** mới trên từng request thay vì tái sử dụng singleton `ObjectMapper` của Spring, tự tạo áp lực cấp phát đối tượng và GC không cần thiết.
   * **`PricingEngine.java` (dòng 108, 224–228):** Mỗi request gọi `Calendar.getInstance()` và tạo 4 đối tượng `BigDecimal` để làm tròn, trong khi JS chỉ dùng `new Date()` và `Math.round()` trên kiểu số dấu phẩy động 64-bit.

---

### Bằng chứng 5: Sai lệch phương pháp đo Microbenchmark & Mâu thuẫn số liệu nội bộ

1. **Đo thời gian $\pi$ không dùng JMH & kích hoạt warmup bên trong request đo:**
   * **`PiCalculationJava.java` (dòng 14, 56–60):** Chỉ warmup JIT 10 lần vòng lặp `100,000` rồi chạy 1 lần duy nhất (`N=1`) cho `100M` và `1B` vòng lặp, không có lặp thống kê hay khoảng tin cậy.
   * **`pi_request.lua` (dòng 7–12):** Cứ mỗi 4 request lại gửi `iterations = 50000000` (`> 10_000_000`), kích hoạt điều kiện `if (iterations > 10_000_000)` trong **`PiController.java` (dòng 23–25)** và **`pi-nestjs-app.ts` (dòng 20–22)** để chạy lại hàm `warmupJIT()` / `warmupEngine()` ngay trong thời gian phục vụ được `wrk` bấm giờ.
2. **Số liệu & cấu hình phần cứng tự mâu thuẫn giữa các báo cáo trong chính repo:**

| Tài liệu trong repo của Trillo | Phần cứng / Phiên bản Java ghi nhận | Kết quả 100M $\pi$ | Kết quả 1B $\pi$ |
| :--- | :--- | :--- | :--- |
| **`README.md`** (dòng 37–49, 196–200) | Apple M4, OpenJDK 21+ | Bun `58.60ms` / Java `123.57ms` / Node `84.22ms` | Bun `521.03ms` / **Java `545.30ms`** / **Node `1,213.66ms`** |
| **`PI_BENCHMARK_RESULTS.md`** (dòng 5–20) | *(Không ghi phần cứng)* | Bun `96.66ms` / Node `111.15ms` / Java `175.71ms` | Bun `958.33ms` / **Java `984.05ms`** / **Node `1,788.66ms`** |
| **`BENCHMARK_RESULTS.md`** (dòng 264–267) | Apple M2, OpenJDK 21 | *(Không bảng Pi chi tiết)* | *(Không bảng Pi chi tiết)* |
| **`FRAMEWORK_PI_RESULTS.md`** (dòng 4, 87) | Apple M1, Java 24.0.2 | *(Web framework: NestJS `114.4ms` vs Spring `171.43ms`)* | — |
| **`REALISTIC_ENTERPRISE_RESULTS.md`** (dòng 270) | Apple M1 | — | — |

Đáng chú ý: Ngay trong cả **`README.md`** lẫn **`PI_BENCHMARK_RESULTS.md`**, ở bài test **1 tỷ vòng lặp tính $\pi$**, **Java nhanh gấp 1.82x – 2.22x so với Node.js**, trái ngược hoàn toàn với tuyên bố tổng kết trên Medium rằng *"JavaScript luôn thắng Java trong tính toán thuần"*.

---

## 3. KẾT LUẬN ĐỐI CHIẾU VỚI MÔ HÌNH DES CỦA NHÓM (CO3007)

1. **Giải thích được hiện tượng thật bằng mô hình lý thuyết:**
   * Trong **TH2 (100% CPU)** của nhóm, cả $M/M/1$ và $M/M/c$ đều chứng minh Virtual Threads hay Event Loop không làm tăng công suất tính toán thuần $c \cdot \mu_{CPU}$ — khớp với kết quả thực tế trong repo Trillo khi Java VT (`4,161 RPS`) không vượt Java Traditional (`4,497 RPS`) ở bài nặng CPU.
   * Trong **TH1 & TH3 (có I/O)**, cơ chế **nhả lượt / unmount Carrier Thread khi chờ I/O** giúp tăng mạnh khả năng phục vụ đồng thời và giảm timeout (tương đồng với mức giảm timeout từ `84.4%` xuống `3.5%` của Spring VT trong kịch bản `Enterprise`).
2. **Ưu thế khoa học của DES so với benchmark thô thiếu kiểm soát:**
   * Mô phỏng DES trong repo này ([run_simulation.py](run_simulation.py) và [verify_validation.py](verify_validation.py)) cô lập hoàn toàn các **Study Factors** ($c, \lambda, \mu_{IO}, \mu_{CPU}$), loại bỏ 100% nhiễu hệ thống ngoài ranh giới (`httpbin.org`, lỗi 404/500, lệch DB pool), đo đầy đủ **Goodput + $E[r], E[w], U, P95, P99$** và kiểm chứng chặt chẽ bằng Định luật Little ($E[n] = \lambda \cdot E[r]$, sai số $< 0.5\%$ ở TH1).

---

## 4. HƯỚNG DẪN EXAMINER TỰ KIỂM CHỨNG ĐỘC LẬP

Examiner có thể clone trực tiếp repo của Francisco Trillo và kiểm tra lại mọi bằng chứng nêu trên bằng 4 lệnh sau:

```bash
git clone https://github.com/Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark.git
cd spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark

# 1. Xác nhận 100% lỗi HTTP ở mốc 87,047 RPS (Node.js Cluster)
cat result_nodejs_fair.txt

# 2. Xác nhận 90.8% - 96.0% lỗi HTTP ở Realistic Enterprise
cat result_realistic_bun.txt
cat result_realistic_java_vt.txt

# 3. Xác nhận route không khớp trong run_simple_fair_benchmark.sh và clustered-server.js
sed -n '65,78p' run_simple_fair_benchmark.sh
grep -n "fastify\." clustered-server.js

# 4. Xác nhận gọi httpbin.org và giới hạn HikariCP = 50
grep -n "httpbin" enterprise-nodejs-server.js src/main/java/com/example/iotbench/EnterpriseService.java
cat src/main/resources/application.yml
```
