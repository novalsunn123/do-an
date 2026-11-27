# Lệnh để bạn tự chạy

**Bản hiện tại là OpenFHE 1.6.0: dùng lệnh ở mục cuối file.** Các mục còn lại viết cho bản 1.0.4, số giờ trong đó là ước tính cũ.

Mỗi lệnh dưới đây chạy FHE dùng gần hết CPU và khoảng 20 GB RAM, nên **chỉ chạy từng lệnh một**, không chạy đồng thời.
Thư mục làm việc cho mọi lệnh:

```bash
cd /home/ubuntu/HE/fhe-backend-main/fhe-backend-main/FHEBatchTest
```

Chạy nền để không mất khi đóng terminal (đổi tên log tùy ý):

```bash
nohup ./run_thread_sweep.sh > /home/ubuntu/HE/sweep.log 2>&1 &
tail -f /home/ubuntu/HE/sweep.log      # xem tiến độ, Ctrl+C để thoát xem (không dừng job)
```

## Bước 1: số luồng và ghim luồng cho một ảnh (#4), khoảng 13 phút mỗi cấu hình

```bash
./run_thread_sweep.sh                                   # 7 cấu hình: default 32 24 16 12 16:pin 12:pin (khoảng 1,5 giờ)
FHE_SWEEP_CONFIGS="default 16 12" ./run_thread_sweep.sh # bản ngắn (khoảng 40 phút)
FHE_SWEEP_REPEATS=2 ./run_thread_sweep.sh               # lặp mỗi cấu hình 2 lần để biết dao động
```

Kết quả: `results/thread_sweep_<giờ>/summary.csv` (thời gian, % CPU, RAM đỉnh, md5 đầu ra, cột
`same_output_as_first` phải là `yes`). Dao động giữa các lần chạy khoảng 0,5%, chênh nhỏ hơn mức đó
thì chưa kết luận được. Muốn thêm timeline CPU chi tiết: thêm `FHE_SWEEP_PROFILE=1` (chậm hơn chút).

## Bước 2: kiểm tra song song giữa các ảnh có cho kết quả giống hệt không (khoảng 1,5–2 giờ)

```bash
./run_parallel_check.sh 2 2        # 2 ảnh Handgun + 2 ảnh Knife, 2 ảnh chạy cùng lúc
./run_parallel_check.sh 2 3 10     # 3 ảnh cùng lúc, mỗi ảnh 10 luồng OpenMP
```

Chạy cùng bản mã hai lần (tuần tự rồi song song), so `md5` từng kết quả. Kết quả nằm ở
`results/parallel_check_<giờ>/`: `md5-comparison.txt` (phải toàn `identical`), `info.txt` (thời gian),
`parallel/benchmark/` và `sequential/benchmark/` (báo cáo chi tiết, timeline CPU/RAM). Nếu có ảnh
`DIFFERENT` thì **đừng dùng song song** và báo lại cho mình.

## Bước 3: chạy nhiều batch

Kiểm tra trước (không chạy gì nặng):

```bash
./run_full_val_staged.sh --check 10
```

Chạy thử nhỏ, 10 ảnh (khoảng 1,5–2 giờ), dùng bản OpenFHE nhanh:

```bash
FHE_SERVER_BUILD=build-opt FHE_VAL_LIMIT=5 ./run_full_val_staged.sh 10
FHE_SERVER_BUILD=build-opt FHE_VAL_LIMIT=5 FHE_IMAGE_PARALLEL=2 ./run_full_val_staged.sh 10
```

Batch 20 ảnh: `FHE_SERVER_BUILD=build-opt ./run_full_val_staged.sh 20` (cần RAM nhiều hơn).

Chạy toàn bộ 190 ảnh (khoảng 25–40 giờ, **chỉ chạy một lần khi đã chọn xong cấu hình**):

```bash
FHE_SERVER_BUILD=build-opt FHE_IMAGE_PARALLEL=2 nohup ./run_full_val_staged.sh 10 > /home/ubuntu/HE/full190.log 2>&1 &
```

Dừng giữa chừng rồi chạy tiếp: `./run_full_val_staged.sh --resume results/staged_full_val_<giờ>`.

## Biến môi trường hay dùng

| Biến | Ý nghĩa |
|---|---|
| `FHE_SERVER_BUILD=build-opt` | Dùng bản OpenFHE NATIVEOPT+TCM (mặc định `build`) |
| `FHE_IMAGE_PARALLEL=n` | Số ảnh xử lý cùng lúc trong một batch (mặc định 1) |
| `FHE_INNER_THREADS=n` | Số luồng OpenMP mỗi ảnh (mặc định: tổng luồng / n) |
| `FHE_OMP_THREADS=n` | `OMP_NUM_THREADS` cho server |
| `FHE_OMP_PIN=1` | Ghim luồng (không dùng cùng `FHE_IMAGE_PARALLEL>1`) |
| `FHE_TIMELINE_SECONDS=s` | Chu kỳ lấy mẫu CPU/RAM (mặc định 5, 0 là tắt) |
| `FHE_SYSMON=0` | Tắt ghi `vmstat` |
| `FHE_VAL_LIMIT=n` | Chỉ chạy n ảnh đầu mỗi lớp |
| `FHE_BASELINE_RUN=<thư mục>` | So sánh với một lần chạy trước |

## File log và benchmark mỗi lần chạy batch

Trong `results/staged_full_val_<giờ>/`: `results.csv`, `summary.txt`, `logs/`, và
`benchmark/`:

| File | Nội dung |
|---|---|
| `benchmark/system-info.txt` | CPU, RAM, thư viện OpenFHE liên kết, biến môi trường |
| `benchmark/vmstat.log` | CPU/RAM toàn máy, 10 giây một dòng |
| `benchmark/batch-*/fhe-benchmark.{json,md}` | Thời gian từng loại phép toán, thời gian từng stage (`stage_wall_seconds.*`, `stage_image_seconds_sum.*`), số ảnh song song |
| `benchmark/batch-*/fhe-benchmark-timeline.csv` | CPU tiến trình, CPU toàn máy, RSS, số luồng theo thời gian, kèm tên stage |
| `benchmark/batch-*/fhe-benchmark-images.csv` | Thời gian từng ảnh theo tầng |
| `benchmark/batch-*/fhe-benchmark-resources.csv` | RSS, CPU, page fault tại cuối mỗi stage |
| `benchmark/timeline-summary.txt` | CPU và RAM trung bình theo stage (cho biết CPU còn trống bao nhiêu) |
| `benchmark/benchmark_summary.{json,md}` | Tổng hợp cả lần chạy (độ chính xác, ma trận nhầm lẫn, thời gian) |

Xem nhanh CPU theo stage của một lần chạy bất kỳ: `python3 summarize_timeline.py results/<thư mục>`.

Lưu ý khi đọc thời gian: khi `FHE_IMAGE_PARALLEL>1`, thời gian từng ảnh là thời gian thực trong lúc
các ảnh khác chạy cùng, nên tổng thời gian ảnh lớn hơn thời gian thực của stage. Tốc độ tăng của
stage = `stage_image_seconds_sum` / `stage_wall_seconds`.

## Bản mới (OpenFHE 1.6.0): chạy đủ 190 ảnh

```bash
cd /home/ubuntu/HE/fhe-v16/FHEBatchTest
FHE_SERVER_BUILD=build-opt FHE_IMAGE_PARALLEL=16 FHE_WORKER_PIN=1 \
  bash ./run_full_val_staged.sh 16 1 > /home/ubuntu/HE/logs/val190_v16.log 2>&1
```

Khoảng 5 giờ 45 phút, cần khoảng 28 GB RAM trống. 

## Lần chạy cuối: 3 kịch bản, log đầy đủ

Chạy từ `/home/ubuntu/HE/fhe-v16/FHEBatchTest`. Log của mỗi lần chạy nằm trong `/home/ubuntu/HE/final_run_logs/`.

Chạy tự động cả 3 kịch bản, không cần bấm gì (khoảng 6 giờ 15 phút, nên chạy trong tmux):

```bash
bash ./run_all_scenarios.sh
```

Hoặc chạy riêng từng kịch bản, cũng tự động:

```bash
bash ./scenario1_single.sh    # 1 ảnh, khoảng 9 phút
bash ./scenario2_batch10.sh   # 10 ảnh cùng lúc, khoảng 19 phút
bash ./scenario3_full190.sh   # 190 ảnh, khoảng 5 giờ 45 phút
```

Màn hình không hiện CPU/RAM. Các số này vẫn được lưu trong `resources.csv`, `threads.csv`, `cpu_cores.csv`.

Xem log:

```bash
bash ./view_log.sh summary        # kết quả và danh sách file
bash ./view_log.sh console        # màn hình, cập nhật trực tiếp
bash ./view_log.sh steps          # từng bước, cập nhật trực tiếp
bash ./view_log.sh threads-live   # tải theo luồng
bash ./view_log.sh resources      # CPU, RAM, swap
bash ./view_log.sh image 2003_0   # log một ảnh, có khi lần chạy xong
bash ./view_log.sh dashboard      # 3 khung trong tmux
```

Chạy tiếp KB3 nếu bị dừng: `bash ./scenario3_full190.sh --resume /home/ubuntu/HE/final_run_logs/<thư mục>`.

## Trang web mô phỏng kịch bản 1: tải ảnh lên, suy luận thật

```bash
cd /home/ubuntu/HE/fhe-v16/FHEWeb
./run_web.sh            # cổng 8080, nghe ở 0.0.0.0, không mật khẩu
./run_web.sh 9000       # đổi cổng
HOST=127.0.0.1 ./run_web.sh   # chỉ cho máy này
```

Mở `http://<địa chỉ máy>:8080/`. Ảnh phải đúng 32×32. Mỗi ảnh chạy thật khoảng 8–9 phút, một ảnh một lúc, tối đa 5 ảnh chờ. Mỗi lần chạy ghi log vào `/home/ubuntu/HE/web_runs/web_<thời gian>_<mã>/` cùng bố cục với kịch bản 1; xem bằng `scenario_tools.py show summary --run <thư mục>`.

Trang dùng chung `FHEBatchTest/batch_test.lock` với các kịch bản: khi một kịch bản đang chạy, trang báo "máy đang bận" và chờ. Ngược lại, kịch bản bằng terminal sẽ từ chối chạy khi một ảnh trên web đang xử lý.

Test (vài giây, dùng chương trình giả): `cd FHEWeb && /home/ubuntu/HE/.venv-fhe/bin/python -m unittest discover -s tests`.

Biến môi trường: `FHE_WEB_THREADS` (mặc định 16), `FHE_WEB_RUNS`, `FHE_WEB_KEEP_DATA` (số lần chạy giữ lại bản mã, mặc định 10), `FHE_WEB_PLAIN=0` (bỏ bước đối chiếu bản rõ), `FHE_WEB_MIN_RAM_GIB` (mặc định 20).

