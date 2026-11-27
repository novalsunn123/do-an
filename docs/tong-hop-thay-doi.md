# Tổng hợp mọi thay đổi: từ bản gốc đến bản OpenFHE 1.6.0

Cập nhật ngày 2026-11-05. File này gom toàn bộ thay đổi theo chủ đề. Nhật ký theo thời gian và số đo từng lần nằm ở `update_time.md`.

## 1. Kết quả

So sánh trên cùng 190 ảnh của tập val, cùng máy (Xeon E5-2696 v4, 32 vCPU, 31,3 GiB RAM).

| Chỉ số | Bản tối ưu trước (1.0.4, 10 ảnh × 3 luồng) | Bản hiện tại (1.6.0, 16 ảnh × 2 luồng) |
|---|---:|---:|
| Độ chính xác | 172/190 = 90,53% | **174/190 = 91,58%** |
| Khoảng tin cậy Wilson 95% | 85,52–93,92% | 86,76–94,75% |
| Handgun / Knife | 87/100, 85/90 | 89/100, 85/90 |
| Lỗi giải mã | 0 | 0 |
| Suy luận mỗi ảnh (trung bình) | 151,6 s | **105,4 s** |
| Tổng thời gian | khoảng 8 giờ 15 phút | **khoảng 5 giờ 45 phút** |
| Sai số logit so với mô hình không mã hóa (TB / lớn nhất) | 0,160 / 0,443 | **0,043 / 0,175** |
| Ảnh FHE đoán khác mô hình không mã hóa | 5 | **1** |
| RSS đỉnh | 25,0 GiB | 26,2 GiB |
| Swap tiến trình đỉnh | 455 MiB | 0 |
| CPU tiến trình trung bình | 55,7% | 66,1% |
| logQP (giới hạn 128-bit theo bảng 1.6.0: 1747) | 1757 | 1725 |

Mô hình không mã hóa đạt 175/190 = 92,11%, nên bản hiện tại chỉ kém mức trần 1 ảnh.

**So từng ảnh với bản trước:** sửa đúng `Handgun/2041_3`, `2042_0`, `2055_2`; sai mới `Handgun/2078_0`. McNemar chính xác p = 0,625, nên **mức tăng 2 ảnh chưa có ý nghĩa thống kê**. Kết quả chắc chắn hơn là sai số logit giảm khoảng 3,7 lần và tốc độ tăng.

**16 ảnh còn sai:**
- Handgun: `2002_0`, `2012_0`, `2016_1`, `2026_0`, `2044_0`, `2055_0`, `2055_1`, `2055_3`, `2059_0`, `2071_0`, `2078_0`.
- Knife: `4141_1`, `4149_3`, `4149_4`, `4149_7`, `4156_0`.
- 15/16 ảnh cũng sai ở mô hình không mã hóa. Ảnh duy nhất FHE đoán khác bản rõ là `Handgun/2055_3` (điểm bản rõ chỉ lệch 0,082, nên sai số FHE đủ để đảo dấu). Ghi chú ngày 06/11: bản trước của file này ghi nhầm là `2078_0`; `2078_0` cũng sai ở bản rõ.

### Tốc độ qua từng bước

Các dòng đo trên số ảnh khác nhau và mỗi cấu hình thường chỉ chạy một lần, nên chỉ dùng để xem xu hướng.

| Cấu hình | Giây/ảnh | Số ảnh đo |
|---|---:|---:|
| Bản gốc, OpenFHE 1.0.4 thường, tuần tự | 890 | 1 |
| Bỏ phép tính trùng trong mạch | 854 | 1 |
| Thêm OpenFHE `NATIVEOPT` + tcmalloc | 766 | 1 |
| Thêm 16 luồng có ghim lõi | 684,5 | 1 |
| 4 ảnh cùng lúc | 241 | 4 |
| 10 ảnh × 3 luồng | 151,6 | 190 |
| 16 ảnh × 2 luồng, giải phóng RAM | 141,1 | 16 |
| Thêm ghim lõi cho từng ảnh | 138,4 | 16 |
| **OpenFHE 1.6.0, tham số và scale mới, 16 ảnh × 2 luồng, ghim lõi** | **105,4** | **190** |
| OpenFHE 1.6.0, 10 ảnh × 3 luồng (demo) | 109,3 | 10 |
| OpenFHE 1.6.0, tuần tự trong `infer_batch` | 456 | 4 |
| OpenFHE 1.6.0, một ảnh riêng lẻ, 16 luồng có ghim (demo) | 517,8 | 1 |

**Đọc đúng mức tăng tốc:**
- Chỉ xét thông lượng khi xử lý nhiều ảnh, bản hiện tại nhanh hơn bản gốc khoảng 8,4 lần (890 → 105,4 s/ảnh).
- Nếu chỉ suy luận một ảnh, mức tăng chỉ khoảng 1,7 lần (890 → 518 s).
- Một batch 16 ảnh vẫn mất khoảng 28 phút, nên mỗi ảnh trong batch phải chờ cả 28 phút mới có kết quả.

## 2. Các phiên bản đã lưu

| Phiên bản | Thư mục | Nhánh | Tag / commit |
|---|---|---|---|
| Bản gốc | `fhe-backend-main/fhe-backend-main` | `main` | `baseline` (`babcf36`) |
| Bản có đo benchmark | như trên | `agent/benchmark-and-rotation-cleanup` | `baseline-metrics` (`6ae41b4`) |
| 1.0.4, 10 ảnh cùng lúc, 90,53% | như trên | `agent/benchmark-and-rotation-cleanup` | `stable-10x3-90.53` (`00f94f9`) |
| 1.0.4 cộng các thử nghiệm vòng 3 | như trên | `agent/optimization-round3` | `1ac2e3f` |
| 1.6.0, 16 ảnh cùng lúc, 91,58% (lần chạy 190 ảnh) | `/home/ubuntu/HE/fhe-v16` | `agent/openfhe-1.6` | `stable-v16-91.58` (`14d9421`) |
| **Bản hiện tại: như trên, thêm hoàn thiện và log** | **`/home/ubuntu/HE/fhe-v16`** | **`agent/openfhe-1.6`** | **`32b67a3`** |

- Lần chạy 190 ảnh của `stable-10x3-90.53` dùng code `2564308`; commit `00f94f9` chỉ thêm `FHE_TRACE` và script demo.
- Nhánh 1.6.0 chưa được gộp vào các nhánh còn lại, và chỉ dùng git cục bộ, không push.
- Từ `baseline` đến bản hiện tại: 45 file, thêm 4.061 dòng, xóa 461 dòng.

## 3. Thay đổi trong mã nguồn

### 3.1. Mạch tính toán (không đổi hàm, số bootstrap hay số ReLU)

Vẫn là ResNet-20 với ảnh 32×32, 21 bootstrap, 19 ReLU bậc 59.

| Thay đổi | File | Chi tiết |
|---|---|---|
| Bỏ phép xoay trùng trong convolution | `FHEServer/src/FHEController.cpp`, `ConvolutionHelpers.h` (mới) | Từ 1 precompute + 8 fast + 4 xoay thường, còn 3 precompute + 8 fast. Áp dụng cho `convbn_initial`, `convbn`, `convbn2`, `convbn3`, `convbn1632sx`, `convbn3264sx` |
| Bỏ phép xoay cuối vòng lặp kênh | như trên | Phép này trùng đúng một chu kỳ. Áp dụng thêm cho `convbn1632dx`, `convbn3264dx` |
| Bỏ `encrypt({0})` | `FHEController.cpp` | 4 chỗ trong downsample |
| Cache plaintext | `FHEController.{h,cpp}`, `ConvolutionHelpers.h` | Mask và scalar được cache theo level và số slot, có mutex, và xóa cùng khóa xoay |

### 3.2. Song song theo ảnh

| Thay đổi | File | Chi tiết |
|---|---|---|
| Chạy nhiều ảnh cùng lúc | `FHEServer/src/ParallelImages.h` (mới), `main.cpp` | `FHE_IMAGE_PARALLEL=n`; mỗi stage của `infer_batch` chạy n ảnh trên các luồng riêng, dùng chung context và khóa. Mặc định `n=1` |
| Số luồng mỗi ảnh | `ParallelImages.h` | `FHE_INNER_THREADS`, mặc định tổng luồng / n |
| Ghim mỗi ảnh vào lõi riêng | `ParallelImages.h` | `FHE_WORKER_PIN=1` (`pinWorkerToCpus`) |
| An toàn đa luồng | `ConvolutionHelpers.h`, `Profiler.{h,cpp}` | `KeyedCache` có mutex; tập khóa xoay đổi từ `thread_local` sang toàn tiến trình |

### 3.3. Bộ nhớ

| Thay đổi | File | Chi tiết |
|---|---|---|
| Trả RAM cho hệ thống | `FHEController.cpp` | `returnFreeMemoryToSystem()` gọi `malloc_trim` và `MallocExtension_ReleaseFreeMemory`, vì `malloc_trim` không có tác dụng với tcmalloc |
| Xóa precomputation bootstrap cũ | `FHEController.cpp` | 1.0.4 xóa qua `m_bootPrecomMap`, 1.6.0 dùng `ClearBootstrapPrecom()`. RSS 4 ảnh từ 20,5 xuống 15,3 GiB |

### 3.4. Chuyển sang OpenFHE 1.6.0 (client và server)

| Thay đổi | File |
|---|---|
| `SPARSE_TERNARY` → `SPARSE_ENCAPSULATED` | `FHEClient/src/FHEController.cpp`, `FHEServer/src/FHEController.cpp` |
| Bỏ `approxBootstrapDepth`; depth = `levelsUsedBeforeBootstrap + GetBootstrapDepth(level_budget, SPARSE_ENCAPSULATED) - 1`, để giữ đầu ra bootstrap ở depth − 9 như các hằng số level của mạch | như trên |
| `OPENFHE_THROW(config_error, "...")` → `OPENFHE_THROW("...")` | `FHEClient/src/Utils.h`, `FHEServer/src/Utils.h` |
| `EvalAdd` cần `Plaintext&` không const, nên tạo bản sao `shared_ptr` | `FHEController.cpp` |
| Đổi tham số experiment 1 | `FHEClient/src/main.cpp` |

### 3.5. Tham số mã hóa của experiment 1

| Tham số | Trước | Sau |
|---|---:|---:|
| Thư viện | OpenFHE 1.0.4 | OpenFHE 1.6.0 |
| `generate_context` | `(16, 52, 48, 2, 3, 3, 59, true)` | `(16, 56, 52, 4, 3, 3, 59, true)` |
| `firstMod` | 52 | 56 |
| Scale | 48 | 52 |
| `dnum` | 2 | 4 |
| Phân bố khóa bí mật | `SPARSE_TERNARY` | `SPARSE_ENCAPSULATED` |
| Multiplicative depth | 23 | 24 |
| logQ | 1157 | 1305 |
| logQP | 1757 | 1725 |
| Không đổi | ring 2^16, level budget {3, 3}, `FLEXIBLEAUTO`, ReLU bậc 59 | |

**Khóa của hai phiên bản không dùng chung được.** Khóa mới dung lượng khoảng 28 GB.

**Chỉ experiment 1 chạy được trên 1.6.0.** Thư viện từ chối tham số cũ của experiment 2, 3, 4 vì logQP vượt bảng 128-bit, nên `FHEClient generate_keys` báo lỗi rõ ràng cho ba experiment này. Thử tạo context cho thấy experiment 2 và 3 cần `dnum` từ 5, experiment 4 cần từ 3, nhưng chưa chạy suy luận với các giá trị đó.

### 3.6. Scale của từng ReLU

File mới `FHEServer/src/ReluScales.h`; `main.cpp` lấy scale từ bảng này thay cho các hằng số. Chọn bằng `FHE_RELU_SCALES=tuned|original`.
- Nhánh `agent/openfhe-1.6`: mặc định `tuned`.
- Nhánh `agent/optimization-round3`: mặc định `original`.

`tuned` = 0,80 / (giá trị tuyệt đối lớn nhất trước ReLU trên tập train). Script tính: `training/tune_relu_scales.py`.

| ReLU | Gốc | Mới |
|---|---:|---:|
| stem | 0,90 | 0,9040 |
| layer1.0.conv1 | 1,00 | 0,8264 |
| layer1.0.residual | 0,52 | 0,7955 |
| layer1.1.conv1 | 0,55 | 0,6257 |
| layer1.1.residual | 0,36 | 0,7236 |
| layer1.2.conv1 | 0,63 | 0,8728 |
| layer1.2.residual | 0,42 | 0,7996 |
| layer2.0.conv1 | 0,57 | 0,5465 |
| layer2.0.residual | 0,40 | 0,5984 |
| layer2.1.conv1 | 0,76 | 0,5075 |
| layer2.1.residual | 0,37 | 0,4734 |
| layer2.2.conv1 | 0,63 | 0,4286 |
| layer2.2.residual | 0,25 | 0,4195 |
| layer3.0.conv1 | 0,63 | 0,6313 |
| layer3.0.residual | 0,40 | 0,5366 |
| layer3.1.conv1 | 0,57 | 0,4403 |
| layer3.1.residual | 0,33 | 0,5763 |
| layer3.2.conv1 | 0,69 | 0,5412 |
| layer3.2.residual | 0,10 | 0,4891 |

Bộ gốc vượt miền [−1, 1] trên tập train: `layer2.1.conv1` đạt 1,576 × 0,76 = 1,20.

### 3.7. Đo đạc và log

| Thay đổi | File |
|---|---|
| Báo cáo `fhe-benchmark.{json,md}`, `-images.csv`, `-resources.csv` | `FHEServer/src/BenchmarkReport.{h,cpp}` (mới), `Profiler.{h,cpp}` |
| Timeline CPU, RSS và số luồng: `fhe-benchmark-timeline.csv` | `Profiler.{h,cpp}` |
| Thời gian từng stage và thời gian cộng dồn của các ảnh | `main.cpp` |
| Log trực tiếp `FHE_TRACE=1` (phép toán lớn), `=2` (mọi phép toán) | `Profiler.{h,cpp}` |
| Mẫu RSS trước và sau khi xóa khóa | `FHEController.cpp` |
| Gắn `[image NN]` vào dòng trace (`setCurrentProfileImage`), đặt tên luồng `image-NN`. Không đổi phần tính toán: `md5` giống hệt trên cùng bản mã | `Profiler.{h,cpp}`, `main.cpp` |

### 3.8. Script và công cụ mới

| File | Dùng để |
|---|---|
| `FHEBatchTest/aggregate_benchmark.py`, `test_aggregate_benchmark.py` | Tổng hợp cả lần chạy, so với lần chạy trước, cùng test |
| `FHEBatchTest/run_full_val_staged.sh` (sửa) | Thêm profile theo batch, `FHE_VAL_LIMIT`, chọn bản build, chạy song song, log hệ thống |
| `FHEBatchTest/run_ab_smoke.sh` | Chạy 2 binary trên cùng bản mã |
| `FHEBatchTest/run_thread_sweep.sh`, `run_workers_sweep.sh`, `run_parallel_check.sh`, `run_ten_parallel.sh`, `run_config_test.sh` | Đo cấu hình luồng và so `md5` với bản tuần tự |
| `FHEBatchTest/run_image_list.sh`, `compare_logits.py` | Chạy một danh sách ảnh cố định và so logit với mô hình không mã hóa |
| `FHEBatchTest/summarize_timeline.py` | Tóm tắt CPU và RAM theo stage |
| `FHEBatchTest/scenario1_single.sh`, `scenario2_batch10.sh`, `scenario3_full190.sh`, `scenario_common.sh` | **3 kịch bản của lần chạy cuối:** chạy tự động, hiển thị tiếng Anh, không hiện CPU/RAM, lưu đủ log |
| `FHEBatchTest/run_all_scenarios.sh` | Chạy lần lượt cả 3 kịch bản, không cần thao tác |
| `FHEBatchTest/scenario_tools.py`, `test_scenario_tools.py` | Lấy mẫu tải máy, lõi và luồng; lọc phần hiển thị; tách log theo ảnh; viết `SUMMARY.md`; 13 test |
| `FHEBatchTest/view_log.sh` | Xem log của một lần chạy, gồm bảng điều khiển tmux |
| `FHEBatchTest/demo_common.sh`, `demo_single.sh`, `demo_batch10.sh` | Bản demo cũ in tiếng Việt, vẫn giữ nhưng không còn khuyến nghị dùng |
| `tools/build_openfhe.sh` | Build OpenFHE theo cấu hình `default` hoặc `optimized` |
| `tools/bootstrap_bench/` | Đo riêng bootstrap, xoay, nhân plaintext, ReLU theo tham số |
| `training/tune_relu_scales.py` | Đo dải trước ReLU và mô phỏng các bộ scale |
| `FHEServer/tests/ConvolutionHelpersTest.cpp`, `ParallelImagesTest.cpp`, `ProfilerSmokeTest.cpp` (mở rộng) | Test C++ |
| `export_weapon_weights.py` (sửa) | Bỏ đường dẫn ghi cứng `/root/HE/...` |

### 3.9. Biến môi trường mới

| Biến | Ý nghĩa |
|---|---|
| `FHE_SERVER_BUILD` | Chọn thư mục build của server, ví dụ `build-opt` |
| `FHE_IMAGE_PARALLEL`, `FHE_INNER_THREADS`, `FHE_WORKER_PIN` | Số ảnh cùng lúc, số luồng mỗi ảnh, ghim lõi |
| `FHE_OMP_THREADS`, `FHE_OMP_PIN` | Số luồng OpenMP và ghim luồng; `FHE_OMP_PIN=1` không dùng cùng `FHE_IMAGE_PARALLEL>1` |
| `FHE_RELU_SCALES` | `tuned` hoặc `original` |
| `FHE_TRACE` | Log trực tiếp quá trình tính toán |
| `FHE_RUN_PROFILE=0`, `FHE_BASELINE_RUN` | Tắt báo cáo theo batch (mặc định bật), so với một lần chạy trước |
| `FHE_TIMELINE_SECONDS`, `FHE_SYSMON` | Chu kỳ lấy mẫu CPU và RAM, ghi `vmstat` |
| `FHE_VAL_LIMIT` | Chỉ chạy n ảnh đầu mỗi lớp |
| `FHE_RUN_DIR` | Thư mục cho lần chạy mới của `run_full_val_staged.sh` |
| `FINAL_RUN_ROOT`, `DEMO_DELAY`, `DEMO_PAUSE`, `DEMO_TUNED` | Thư mục log và nhịp chạy của 3 kịch bản |
| `FHE_SWEEP_KEYSET`, `FHE_SWEEP_CONFIGS`, `FHE_SWEEP_REPEATS`, `FHE_SWEEP_PROFILE` | Cấu hình các script đo |
| `BENCH_DNUM`, `BENCH_FIRST_MOD`, `BENCH_LEVELS`, `BENCH_SCALE`, `BENCH_PARAMS_ONLY` | Tham số của `bootstrap_bench` |

## 4. Các hướng đã thử

| Hướng | Số đo | Quyết định |
|---|---|---|
| OpenFHE 1.6.0 (16 ảnh × 2 luồng, `dnum=3`, 4096 / 16384 slot) | Bootstrap 66 → 43 s, 79 → 55 s; xoay 0,168 → 0,076 s; nhân plaintext 0,0086 → 0,0021 s; ReLU 4,3 → 2,2 s | **Giữ** |
| `SPARSE_ENCAPSULATED` (1.6.0, 52/48) | Chính xác bootstrap 8,8–9,0 → 10,3 bit | **Giữ** |
| Scale 52, `firstMod` 56, `dnum=4` | Khoảng 15 bit so với 10,4 bit; bootstrap 8,3–8,8 s so với 8,0–8,8 s của các cấu hình scale 48 (1 ảnh × 8 luồng, 4096 slot) | **Giữ** |
| Bộ scale `tuned` | 16 ảnh khó: sai số logit 0,110 → 0,055, lớn nhất 0,322 → 0,175; ảnh lật 2 → 1; ảnh đúng 8 → 7; cùng 104,5 s/ảnh | **Giữ** |
| Xóa precomputation cũ | RSS 4 ảnh 20,5 → 15,3 GiB, `md5` 4/4 giống hệt | **Giữ** |
| 16 ảnh × 2 luồng (1.0.4) | 152 → 141,1 s/ảnh, `md5` 10/10 | **Giữ** |
| Ghim lõi từng ảnh | 141,1 → 138,4 s/ảnh, `md5` 16/16 | **Giữ** |
| OpenFHE `NATIVEOPT` + tcmalloc | 854 → 766 s/ảnh | **Giữ** |
| Song song nhiều ảnh | 707 → 241 s/ảnh với 4 ảnh, `md5` 4/4 | **Giữ** |
| Bỏ phép tính trùng trong mạch | 890 → 854 s/ảnh | **Giữ** |
| Huge pages | 138,4 → 138,2 s/ảnh | Bỏ, đã trả về `madvise` |
| clang-18 trên 1.0.4 | Bootstrap 67 → 62 s, 79 → 74 s | Bỏ, vì bản cuối dùng 1.6.0 |
| clang-18 trên 1.6.0 | Bootstrap song song 49–53 s so với 43 s của gcc | Bỏ |
| Tăng `firstMod` nhưng giữ scale 48 | 50: 9,4 bit; 51: 10,1; 52: 10,4; 53: 10,2–10,5; 54: 9,0; 56: 9,0; 58: báo lỗi | Bỏ |
| `dnum=2` trên 1.6.0 | Thư viện từ chối vì logQP vượt bảng 128-bit | Không dùng được |

**Thay đổi không rõ lợi về tốc độ:** sau khi xóa precomputation, 4 ảnh cùng lúc đo được 255,9 s/ảnh so với 241 s/ảnh trước đó. Mỗi bên chỉ đo một lần nên chưa rõ nguyên nhân.

## 5. Môi trường

| Thành phần | Trạng thái |
|---|---|
| `/home/ubuntu/HE/openfhe-1.6.0-gcc` | **OpenFHE 1.6.0 dùng cho bản cuối**, `NATIVEOPT` + tcmalloc |
| `/home/ubuntu/HE/openfhe-optimized` | OpenFHE 1.0.4, `NATIVEOPT` + tcmalloc |
| `/usr/local` | OpenFHE 1.0.4 thường |
| `/home/ubuntu/HE/openfhe-1.0.4-clang`, `openfhe-1.6.0-clang` | Chỉ để so sánh, có thể xóa |
| `autoconf`, `automake`, `libtool`, `clang-18`, `libomp-18-dev` | Đã cài qua apt, xem `requirements.md` |
| `transparent_hugepage` | Đã thử `always`, hiện là `madvise` |

`NATIVEOPT` biên dịch riêng cho CPU của máy build, nên phải build lại OpenFHE khi đổi máy.

## 6. Kết quả và tài liệu

| Thứ | Đường dẫn |
|---|---|
| Kết quả 190 ảnh bản hiện tại | `/home/ubuntu/HE/fhe-v16/FHEBatchTest/results/staged_full_val_20261105_002651/` (`results.csv`, `summary.txt`, `benchmark/benchmark_summary.md`) |
| Kết quả 190 ảnh bản trước | `fhe-backend-main/fhe-backend-main/FHEBatchTest/results/staged_full_val_20261103_043353/` |
| Đo cấu hình | `fhe-backend-main/fhe-backend-main/FHEBatchTest/results/config_tests/summary.tsv` |
| So 2 bộ scale trên 16 ảnh | `fhe-v16/FHEBatchTest/results/image_lists/boundary/` |
| Log | `/home/ubuntu/HE/logs/` (`val190_v16.log`, `val190_parallel10.log`, `bench_boot2.log`, `phaseA.log`, `phaseB.log`, `tune_scales.log`) |
| Log của lần chạy cuối | `/home/ubuntu/HE/final_run_logs/` (hiện còn trống) |
| Các hướng tối ưu chưa làm | `/home/ubuntu/HE/tiem_nang.md` |
| Nhật ký theo thời gian | `/home/ubuntu/HE/update_time.md` |
| Lệnh chạy | `/home/ubuntu/HE/lenh-chay.md` |
| Cài đặt | `/home/ubuntu/HE/requirements.md` |
| Bối cảnh tối ưu | `/home/ubuntu/HE/fhe-optimization-context.md` |
| Ghi nhớ dự án | `.heart-memory/` trong repo |

## 7. Bảo mật

- **Mức 128-bit:** bản trước có logQP 1757, đạt bảng 1.0.4 (1772) nhưng vượt bảng 1.6.0 (1747). Bản hiện tại có logQP 1725, đạt theo bảng 1.6.0.
- **Phân bố khóa:** `SPARSE_ENCAPSULATED` vẫn không phải phân bố của HE standard, nên 128-bit ở đây chỉ là theo bảng của OpenFHE.
- **Xác suất lỗi giải mã:** theo tài liệu OpenFHE 1.6, `SPARSE_TERNARY` khoảng 2^-23 và `SPARSE_ENCAPSULATED` khoảng 2^-138 khi ciphertext đầy slot. Mình trích lại, chưa kiểm chứng riêng.
- **Khóa riêng:** đã kiểm tra `FHEServer` trong `fhe-v16` không có `secret-key`. Khóa, trọng số và bản mã không được commit.

## 8. Hạn chế và việc chưa làm

- Mỗi cấu hình thường chỉ chạy một lần, nên chưa biết dao động của các mức chênh nhỏ như ghim lõi (−1,9%).
- Chưa có tập test độc lập. Bộ scale tính từ tập train, nhưng việc chọn bộ cuối dùng 16 ảnh của tập val, theo sai số logit.
- Mô phỏng không nhiễu cho `tuned` được 174/190 so với 175/190 của bộ gốc, tức độ chính xác không phải lý do chọn bộ này.
- Muốn tăng độ chính xác tiếp phải cải thiện mô hình, vì mức trần hiện là 175/190.
- Sau lần chạy 190 ảnh, mặc định scale đổi sang `tuned`. Chưa chạy lại đủ 190 ảnh, nhưng demo 10 ảnh với bản build mới cho logit lệch tối đa 0,00035 so với lần chạy đó.
- Tham số mới đo được khoảng 15 bit ở 4096 slot và 13,8 bit ở 16384 slot, mỗi số từ rất ít lần đo.
- Máy ít RAM hơn phải giảm số ảnh cùng lúc: RSS đỉnh là 13,7 GiB với 1 ảnh, 20,4 GiB với 10 ảnh, 26,2 GiB với 16 ảnh, trên tổng 31,3 GiB.
- Hướng dẫn cài mới trong `build.md` chưa được thử lại từ đầu trên máy sạch.
- `run_test.sh` và `rerun_problem_images.sh` có sẵn từ bản gốc, vẫn dùng đường dẫn cũ và chưa được sửa.
- Nhánh `agent/openfhe-1.6` chưa gộp vào `main`, và commit mới nhất nằm sau tag `stable-v16-91.58`.
- Hai thư mục build `build-clang`, `build-opt2` chưa được track trong repo chính.
- Các file `.md` trong `/home/ubuntu/HE/` nằm ngoài git, nên không có lịch sử phiên bản.

## 8b. Demo đã chạy thử (OpenFHE 1.6.0, mỗi cấu hình một lần)

| Demo | Suy luận | Kết quả | RSS đỉnh |
|---|---:|---|---:|
| `demo_single.sh` (16 luồng có ghim) | 517,8 s | Đúng | 13,7 GiB |
| `DEMO_TUNED=0 demo_single.sh` (luồng mặc định) | 526,8 s | Đúng | 13,7 GiB |
| `demo_batch10.sh` | 1093,0 s, 109,3 s/ảnh | Đúng 10/10 | 20,4 GiB |

Lần đầu chạy, `demo_batch10.sh` chạy ngay sau `demo_single.sh` báo `batch_test.lock đang bị giữ`, vì bộ theo dõi CPU/RAM giữ file khóa. Lỗi đã sửa và chạy lại đúng thứ tự đó thì đạt.

## 9. Danh sách commit

| Commit | Ngày | Nội dung |
|---|---|---|
| `babcf36` | 2026-11-01 | Bản gốc (tag `baseline`) |
| `ccf271d` | 2026-11-01 | Sửa đường dẫn script export |
| `6ae41b4` | 2026-11-01 | Báo cáo benchmark chi tiết (tag `baseline-metrics`) |
| `f78113b` | 2026-11-01 | Bỏ phép xoay trùng và mã hóa lại trong mạch |
| `3615dcc` | 2026-11-01 | Trả RAM sau khi xóa khóa, thêm script build OpenFHE |
| `2714fdd` | 2026-11-02 | Sửa liên kết tcmalloc |
| `441dd5f` | 2026-11-02 | Song song nhiều ảnh, timeline CPU và RAM |
| `f08234a` | 2026-11-03 | Script đo số ảnh cùng lúc |
| `2564308` | 2026-11-03 | Ghi nhớ dự án, kết quả 190 ảnh |
| `00f94f9` | 2026-11-03 | `FHE_TRACE` và script demo (tag `stable-10x3-90.53`) |
| `880d1bc` | 2026-11-04 | Giải phóng precomputation, ghim lõi từng ảnh, `bootstrap_bench` |
| `1ac2e3f` | 2026-11-04 | Chọn được bộ scale ReLU, script tính scale |
| `499af2b` | 2026-11-04 | Chuyển client và server sang OpenFHE 1.6.0 |
| `f8e36c2` | 2026-11-05 | Mặc định bộ scale mới, ghi kết quả 190 ảnh |
| `14d9421` | 2026-11-05 | Cập nhật thời gian trong script demo (tag `stable-v16-91.58`) |
| `0adabea` | 2026-11-05 | Hoàn thiện sau khi chạy demo: sửa lỗi khóa, từ chối experiment 2–4, sửa tài liệu cài đặt |
| `e69b957` | 2026-11-05 | Log đầy đủ cho 3 kịch bản, hiển thị tiếng Anh, thư mục `final_run_logs` |
| `32b67a3` | 2026-11-05 | Chạy tự động bằng `run_all_scenarios.sh`, bỏ CPU/RAM khỏi màn hình |

## 10. Đính chính so với các báo cáo trước

- **RAM:** báo cáo trước ghi "27,5 GB trên 31 GB" là trộn hai đơn vị. Số đúng: 27.518.900 kB = 26,2 GiB trên 31,3 GiB, tức khoảng 84%. Bản trước cũng vậy: "26,2 GB" thực ra là 25,0 GiB. Mức chênh giữa hai bản không đổi.
- **"Nhanh hơn 8,4 lần":** con số này chỉ đúng với thông lượng. Suy luận một ảnh riêng lẻ nhanh hơn khoảng 1,7 lần (890 → 518 s). Bản trước của file này ghi "khoảng 2 lần", dựa trên 456 s đo tuần tự trong `infer_batch`.
- **Thời gian mỗi ảnh:** 105,4 s lấy từ `benchmark_summary.md`, còn `summary.txt` ghi 105,7 s vì tính theo cách khác trong script. File này dùng 105,4 s.
- **"16 ảnh × 2 luồng" và "10 ảnh × 3 luồng":** không chính xác. OpenFHE 1.6.0 bỏ qua `omp_set_num_threads`, nên mỗi ảnh chạy nhiều luồng hơn (khoảng 7 luồng hoạt động khi chạy 10 ảnh). Số 2 chỉ đúng với số CPU mỗi ảnh được ghim. Xem hướng 0 trong `tiem_nang.md`.
- **Công thức dự đoán 16 ảnh × 2 luồng:** dự đoán 122 s/ảnh, đo thật 141,1 s/ảnh (−7% thay vì −20%).
- **Gợi ý thử 12 ảnh cùng lúc:** sai, vì 32/12 làm tròn còn 2 luồng, nên 16 ảnh tốt hơn.
