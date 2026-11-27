# TỔNG HỢP BẰNG CHỨNG SAI LỆCH TRONG BÀI VIẾT & REPO BENCHMARK CỦA FRANCISCO TRILLO

**Đối tượng kiểm chứng:**
* **Bài viết Medium:** *"In Defense of Java Spring Boot and Node.js: What My Benchmarks Really Reveal About Enterprise Performance"* (21/09/2025)
  * https://medium.com/@fr.trillo7/java-vs-node-js-vs-bun-spring-boot-nestjs-9a84db4fe5aa
* **Repository GitHub:** `Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark`
  * https://github.com/Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark

Tài liệu này liệt kê các bằng chứng kỹ thuật trích trực tiếp từ mã nguồn (`.java`, `.ts`, `.js`, `.sh`, `.lua`, `.yml`) và file log `wrk` thô (`result_*.txt`) được commit trong repo trên để Examiner kiểm chứng độc lập.

---

## 1. Con số "Node.js Cluster 87,047 RPS (nhanh hơn Java 196 lần)" là 100% lỗi HTTP 404

Trong bài viết Medium và `BENCHMARK_RESULTS.md` (dòng 41–44), Trillo công bố:
* **Node.js Cluster Mode:** `87,047 RPS`, Latency trung bình `35ms`
* **Java Virtual Threads:** `444 RPS`, Latency trung bình `1.72s`

**Bằng chứng sai lệch trực tiếp trong repo:**

1. **Script chạy nhầm server không có endpoint (`run_simple_fair_benchmark.sh`, dòng 65–76):**
   ```bash
   node clustered-server.js > /dev/null 2>&1 &
   ...
   if curl -s http://localhost:8080/enterprise/health > /dev/null; then
       run_test "Node.js Cluster (8 cores)" 8080 "result_nodejs_fair.txt"
   ```
   Lệnh `curl -s` **không dùng cờ `-f` (`--fail`)**, nên khi server trả mã lỗi HTTP `404`, `curl` vẫn trả exit code `0` khiến script hiểu nhầm là server khỏe và cho `wrk` bắn vào `POST /enterprise/process`.

2. **Server `clustered-server.js` hoàn toàn không có route `/enterprise/process`:**
   Kiểm tra toàn bộ 154 dòng của `clustered-server.js` chỉ có 2 route:
   * Dòng 85: `fastify.post('/ingest', ...)`
   * Dòng 132: `fastify.get('/health', ...)`

3. **File kết quả thô `result_nodejs_fair.txt` xác nhận 100% request bị lỗi:**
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
   **5.231.877 / 5.231.877 request (100.0%) nhận mã `Non-2xx or 3xx` (404 Not Found).** Hàm `run_test` ở dòng 39 chỉ `grep "Requests/sec:"` mà không kiểm tra số lỗi, biến tốc độ trả trang `404` của Fastify thành thành tích "Enterprise I/O 87,047 RPS".
   *(Ghi chú thêm: Khi chạy đúng route `/ingest` trong `result_clustered_node.txt`, kết quả của Node.js Cluster là `9,302.95 RPS` với Latency `216.85ms` và `7,591 timeouts`.)*

---

## 2. Kết quả Realistic Enterprise ("Bun 25,345 RPS vs Java 4,161 RPS") có 56.8%–96.0% request thất bại (HTTP 500)

Trong `REALISTIC_ENTERPRISE_RESULTS.md` (dòng 60–67) và bài viết Medium, tác giả công bố ở endpoint `/api/process-order`:
* **Bun Single Thread:** `25,345 RPS` (gấp 6.1x Java VT)
* **Node.js Cluster:** `14,725 RPS` (gấp 3.5x Java VT)
* **Java Virtual Threads:** `4,161 RPS`

**Bằng chứng sai lệch trực tiếp trong các file `result_realistic_*.txt`:**

| File log `wrk` thô trong repo | Tổng request | `Non-2xx or 3xx responses` | Tỷ lệ lỗi HTTP | Socket errors | RPS báo cáo |
| :--- | ---: | ---: | :---: | :--- | ---: |
| `result_realistic_bun.txt` | 1,522,341 | **1,461,415** | **96.0%** | 0 | 25,345.36 |
| `result_realistic_java_vt.txt` | 250,184 | **227,046** | **90.8%** | connect 1,376; read 539 | 4,161.39 |
| `result_realistic_java_traditional.txt` | 270,198 | **235,660** | **87.2%** | connect 1,118; read 3,121 | 4,497.81 |
| `result_realistic_nodejs.txt` | 371,443 | **311,202** | **83.8%** | read 948 | 6,185.86 |
| `result_realistic_nodejs_cluster.txt` | 884,285 | **502,192** | **56.8%** | 0 | 14,725.52 |

**Nguyên nhân trực tiếp trong mã nguồn:**
1. **Lỗi trùng Primary Key liên tục khi lưu đơn hàng:**
   * `realistic-bun-server.ts` (dòng 452): `const orderId = Date.now() + Math.floor(Math.random() * 1000);`
   * `OrderService.java` (dòng 239): `Long orderId = System.currentTimeMillis() + (long) (Math.random() * 1000);`
   * Bảng `orders` đặt `id` làm `PRIMARY KEY`. Khi chạy hàng ngàn RPS, nhiều request trong cùng 1 mili-giây sinh trùng `orderId`, gây lỗi constraint DB và văng HTTP `500`. Request chết sớm (fail-fast) trên Bun giúp quay vòng kết nối nhanh hơn, tạo ra con số ảo `25,345 RPS` dù 96% giao dịch thất bại.
2. **Ném Exception nghiệp vụ ngay trên dữ liệu test:**
   * `validateBusinessRules` (`realistic-bun-server.ts` dòng 446–448; `OrderService.java` dòng 233–235) ném `Error`/`RuntimeException` (HTTP `500`) với mọi đơn hàng `EU` có `totalAmount > 1000.0` phát sinh từ `order_payload.lua`.

---

## 3. Gọi API công cộng ngoài Internet (`httpbin.org`) trong bài đo local

Trong kịch bản `/enterprise/process`:
* **`src/main/java/com/example/iotbench/EnterpriseService.java` (dòng 219–235):**
  ```java
  restTemplate.getForObject("https://httpbin.org/delay/1", String.class);
  ```
* **`enterprise-nodejs-server.js` (dòng 238–269):**
  ```javascript
  hostname: 'httpbin.org',
  path: '/delay/1',
  ...
  timeout: 3000
  ```

Cả Java lẫn Node.js đều gọi thẳng tới dịch vụ công cộng `https://httpbin.org/delay/1` trên Internet dưới tải **2.000 kết nối đồng thời**, chỉ rơi vào fallback sleep `100ms` (`Thread.sleep(100)` / `setTimeout 100`) khi `httpbin.org` lỗi, timeout hoặc chặn rate-limit. Độ trễ đo được chịu chi phối trực tiếp bởi mạng Internet ngoài ý muốn.

---

## 4. Bất đối xứng code & cấu hình giữa các nền tảng so sánh

1. **Bật `logger: true` trên Node.js nhưng tắt trên Bun:**
   * `enterprise-nodejs-server.js` (dòng 1) khởi tạo `const fastify = require('fastify')({ logger: true });`, ép Node.js ghi JSON log ra stdout cho từng request. `enterprise-bun-server.ts` không ghi log stdout.
2. **Stub code giả lập trong script "Fair" của Bun (`run_fair_enterprise_benchmark.sh`, dòng 189–202):**
   * Khi sinh 8 instance Bun qua `nginx`, file `bun-enterprise-server-$i.ts` cắt bỏ toàn bộ DB SQLite, File I/O và HTTP external call, chỉ trả thẳng JSON tĩnh (`risk_assessment: 42.5`, `processing_time_ms: Math.random() * 100`).
3. **Bất đối xứng hoàn toàn ở `/ingest` (`clustered-server.js` vs `IngestService.java`):**
   * `clustered-server.js` (dòng 49): 8 worker Node.js mở **8 DB SQLite `:memory:` riêng biệt** (không tranh chấp khóa ghi).
   * `clustered-server.js` (dòng 111–114): `doBackgroundWork` (`setTimeout 50ms`) được gọi kiểu **fire-and-forget** (không `await`, trả HTTP response ngay lập tức).
   * `IngestService.java` (dòng 36): Khởi tạo **`new ObjectMapper().writeValueAsString(p)`** mới trên mỗi request thay vì dùng singleton `ObjectMapper`.
4. **Giới hạn HikariCP làm nghẽn DB trước khi Virtual Threads phát huy hết tải (`src/main/resources/application.yml`, dòng 14–17):**
   * `hikari.maximum-pool-size: 50` dùng chung một H2 DB cho 2.000 kết nối đồng thời. Trong `result_enterprise_spring_vt_off.txt` vs `result_enterprise_spring_vt_on.txt`, bật Virtual Threads giúp RPS tăng từ `152.24` lên `507.02` và giảm timeout từ `7,723` xuống `1,059`, nhưng bị nghẽn tiếp tại ngưỡng 50 DB connections + `httpbin.org`.
5. **Bất đồng nhất kiểu dữ liệu tính toán trong `PricingEngine.java`:**
   * `PricingEngine.java` (dòng 108, 224–228) tạo mới `Calendar.getInstance()` và 4 đối tượng `BigDecimal` cho mỗi request, trong khi `realistic-bun-server.ts` dùng `new Date()` và `Math.round()` trên float64.
6. **File rác File I/O còn sót trong repo:**
   * Hàm `generateFileReport` ghi/đọc/xóa file `report_<uuid>.txt` trên đĩa; hàng loạt file `report_*.txt` chưa dọn bị commit trực tiếp vào repo gốc.

---

## 5. Sai lệch kỹ thuật đo CPU ($\pi$) & Mâu thuẫn số liệu ngay trong repo

1. **Đo microbenchmark Java không dùng JMH & lặp warmup ngay trong request đo:**
   * `PiCalculationJava.java` (dòng 14, 56–60): Chỉ warmup 10 lần hàm `100_000` vòng rồi đo đơn lẻ 1 lần chạy (`N=1`) bằng `System.nanoTime()`.
   * `pi_request.lua` (dòng 7–12) gửi xen kẽ `iterations = 50000000` ở mỗi request thứ 4, kích hoạt nhánh `if (iterations > 10_000_000)` trong `PiController.java` (dòng 23–25) và `pi-nestjs-app.ts` (dòng 20–22) chạy lại `warmupJIT()` / `warmupEngine()` ngay trong thời gian phục vụ bị `wrk` tính vào latency.
   * Trong `FRAMEWORK_PI_RESULTS.md`, tác giả chỉ trích kết quả đơn lẻ 100M vòng (`114.4ms` vs `171.43ms`); trong khi kết quả tải `wrk` của Spring (`result_framework_spring_pi.txt`: `193.51 RPS`, Avg `2.51s`) không có file `result_framework_nestjs_pi.txt` đối ứng trong repo.
2. **Mâu thuẫn phần cứng, phiên bản Java và số liệu $\pi$ giữa các file Markdown của cùng tác giả:**

| Tài liệu trong repo | Phần cứng / Java ghi nhận | Kết quả 100M $\pi$ | Kết quả 1B $\pi$ |
| :--- | :--- | :--- | :--- |
| `README.md` (dòng 37–49, 196–200) | Apple M4, OpenJDK 21+ | Bun `58.60ms` / Java `123.57ms` / Node `84.22ms` | Bun `521.03ms` / **Java `545.30ms`** / **Node `1,213.66ms`** |
| `PI_BENCHMARK_RESULTS.md` (dòng 5–20) | *(Không ghi)* | Bun `96.66ms` / Node `111.15ms` / Java `175.71ms` | Bun `958.33ms` / **Java `984.05ms`** / **Node `1,788.66ms`** |
| `BENCHMARK_RESULTS.md` (dòng 264–267) | Apple M2, OpenJDK 21 | — | — |
| `FRAMEWORK_PI_RESULTS.md` (dòng 4, 87) | Apple M1, Java 24.0.2 | — | — |
| `REALISTIC_ENTERPRISE_RESULTS.md` (dòng 270) | Apple M1 | — | — |

*(Lưu ý: Ngay trong chính `README.md` và `PI_BENCHMARK_RESULTS.md`, ở bài test **1 tỷ vòng lặp**, **Java nhanh hơn Node.js 1.82x – 2.22x**, trái ngược với kết luận tổng quát trên Medium rằng JS luôn thắng Java trong tính toán thuần).*

---

## 6. Bộ lệnh để Examiner kiểm chứng trực tiếp

```bash
git clone https://github.com/Frtrillo/spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark.git
cd spring-boot-virtual-threads-off-vs-on-vs-nodejs-typescript-benchmark

# 1. Kiểm tra 5,231,877 / 5,231,877 lỗi Non-2xx ở mốc 87,047 RPS
cat result_nodejs_fair.txt
sed -n '65,78p' run_simple_fair_benchmark.sh
grep -n "fastify\." clustered-server.js

# 2. Kiểm tra 56.8% - 96.0% lỗi Non-2xx ở Realistic Enterprise & nguyên nhân trùng PK
cat result_realistic_bun.txt
cat result_realistic_java_vt.txt
cat result_realistic_java_traditional.txt
cat result_realistic_nodejs.txt
cat result_realistic_nodejs_cluster.txt
sed -n '441,458p' realistic-bun-server.ts
sed -n '226,248p' src/main/java/com/example/iotbench/OrderService.java

# 3. Kiểm tra gọi httpbin.org, logger: true, HikariCP=50, stub Bun, new ObjectMapper
grep -n "httpbin" enterprise-nodejs-server.js src/main/java/com/example/iotbench/EnterpriseService.java
head -n 5 enterprise-nodejs-server.js
cat src/main/resources/application.yml
sed -n '185,205p' run_fair_enterprise_benchmark.sh
sed -n '26,40p' src/main/java/com/example/iotbench/IngestService.java

# 4. Kiểm tra mâu thuẫn số liệu Pi & phần cứng giữa các file kết quả
sed -n '35,50p;195,201p' README.md
cat PI_BENCHMARK_RESULTS.md
sed -n '261,268p' BENCHMARK_RESULTS.md
```
