# Nhật ký thay đổi

Mục mới nhất ở trên cùng. Bản tổng hợp mọi thay đổi theo chủ đề: `tong-hop-thay-doi.md`.

Repo git cục bộ: `fhe-backend-main/fhe-backend-main` (nhánh `agent/benchmark-and-rotation-cleanup`, `agent/optimization-round3`) và worktree `/home/ubuntu/HE/fhe-v16` (nhánh `agent/openfhe-1.6`, bản hiện tại).

## 2026-11-08: Rà soát và sửa bản đồ án 72 trang

**Đã làm:**
- Rà nội dung, định dạng Word, ngữ pháp và văn phong bản 72 trang bằng 4 skill tiếng Việt (`docx/.claude/skills/`).
- Kiểm tra cả 32 tài liệu tham khảo qua Crossref, trang gốc và các đường link.
- Tạo bản sửa `docx/Do_an_tot_nghiep_Trinh_Huu_Quang_Anh_ban_sua_72trang_da_ra_soat.docx` (72 trang theo LibreOffice). File 72 trang cũ giữ nguyên.

Chi tiết nằm trong `docx/RA_SOAT_BAN_72_TRANG.md`.

**Kết quả:**
- Mọi link trong danh mục còn mở được (Kaggle chặn truy cập tự động, nhưng API Kaggle xác nhận bộ dữ liệu tồn tại).
- Sửa 3 lỗi trong danh mục: tên bộ dữ liệu [21], tên tác giả [24] (Chao Jin), tên tác giả [11] (Agüera y Arcas).
- Số trang của [5] chưa xác minh được.
- Số tài liệu được trích trong bài tăng từ 10/32 lên 31/32; còn [21] và 8 chỗ trích dẫn trống chờ tác giả.

**Kiểm tra:**
- Script validate.py của skill docx báo đạt.
- So từng từ giữa hai file: 99 chỗ khác nhau, tất cả đều thuộc danh sách sửa.
- Xem lại cả 72 trang trong bản PDF xuất bằng LibreOffice.
- Chưa mở bằng Microsoft Word.

## 2026-11-08: Trang web mô phỏng kịch bản 1 (tải ảnh lên, suy luận thật)

**Đã làm:** thư mục mới `fhe-v16/FHEWeb/` (chưa commit): `server.py` (HTTP, hàng đợi, SSE), `pipeline.py` (mã hóa, suy luận, giải mã, đối chiếu bản rõ), `images.py` (kiểm tra ảnh, vẽ bản mã thành ảnh nhiễu), `plain_infer.py`, `make_reference.py` + `reference_timeline.json` (tỉ lệ tiến độ lấy từ `steps.log` của kịch bản 1), `static/` (giao diện tiếng Việt), `run_web.sh`, `tests/`. Chạy: `./run_web.sh [cổng]`, nghe `0.0.0.0`, không mật khẩu.

**Hành vi:** chỉ nhận ảnh đúng 32×32 (PNG, JPEG, BMP, WebP, tối đa 2 MB), ảnh khác kích thước bị từ chối. Mỗi ảnh chạy thật: `FHEClient encrypt`, `FHEServer infer` (16 luồng ghim lõi, cùng biến môi trường như `scenario1_single.sh`), `FHEClient decrypt`, rồi so với mô hình bản rõ. Một ảnh một lúc, tối đa 5 ảnh chờ, mỗi IP một ảnh. Dùng chung `FHEBatchTest/batch_test.lock` với các kịch bản. Log mỗi lần chạy ở `/home/ubuntu/HE/web_runs/` cùng bố cục kịch bản 1.

**Không đổi:** mã C++ (`FHEClient`, `FHEServer`), hai binary, `scenario_tools.py` và các script kịch bản; `git diff` chỉ có `FHEWeb/` mới và 3 file `demo_*.sh` bị xóa từ trước (đã stage, chưa commit).

**Kiểm tra:**
- 16 unit test đạt (5 lần chạy liên tiếp), dùng chương trình giả: kiểm tra tải lên, ảnh sai kích thước, path traversal, ảnh nhiễu 256×256, một lần chạy đủ bước, nối lại SSE, hủy job đang chạy (không sót tiến trình), hàng đợi và khóa.
- Giao diện kiểm tra bằng Chromium headless: máy tính, chế độ tối, điện thoại 390 px (không tràn ngang), tải lại trang giữa chừng vẫn nối lại, không có lỗi JS.
- **Chạy thật một ảnh** `Handgun/2001_0.png` qua trình duyệt: Handgun +4,30236 / Knife −4,29701, dự đoán Handgun, đúng; kịch bản 1 cho +4,30241 / −4,29705 (lệch 5e-5, do nhiễu mã hóa khác nhau). Mã hóa 1,6 s, suy luận 516,9 s (kịch bản 1: 500,4 s, chậm hơn 3,3%; Layer 2 160 s so với 151 s). **Chưa xác định nguyên nhân**: lần này có trình duyệt giả lập đang mở và bộ thu số liệu chạy kèm. RSS đỉnh của server 13,7 GiB, bằng kịch bản 1.
- Bản đối chiếu PyTorch cho +4,375 / −4,370, lệch FHE 0,073, cùng dự đoán.

**Chưa kiểm tra:** truy cập từ máy khác trong mạng (không có máy thứ hai; tường lửa hoặc security group của máy do bạn quản lý); nhiều người dùng cùng lúc bằng IP khác nhau với FHEServer thật (chỉ thử với chương trình giả).

**Cài đặt:** không thêm gói nào cho dự án. Chỉ để kiểm thử, cài Playwright và Chromium vào thư mục tạm của phiên, thư viện hệ thống giải nén vào thư mục tạm (xem `requirements.md`).

## 2026-11-06: Sửa đồ án Word theo bản chạy cuối

**Đã làm:** tạo `docx/Do_an_tot_nghiep_Trinh_Huu_Quang_Anh_ban_sua.docx` (file gốc không đổi), bản xem trước PDF, `docx/DANH_SACH_THAY_DOI.md` và `docx/build/` (tập lệnh dựng lại). Chương 3, Kết luận và Phụ lục dùng số liệu của bản chạy cuối; Chương 2 thêm 19 công thức và mục bootstrapping.

**Số liệu mới:** hai lần chạy 190 ảnh cùng mã; dùng lần cuối: 174/190, bản rõ 175/190, trùng 189/190, sai số logit trung bình 0,0434.

**Đính chính:** ảnh FHE đoán khác bản rõ là `Handgun/2055_3`, không phải `2078_0` (đã sửa `tong-hop-thay-doi.md`).

**Kiểm tra:** file qua kiểm tra XML của skill docx và mở được bằng LibreOffice. **Chưa mở bằng Word.** Có 9 trích dẫn trống từ file gốc, cần bạn điền.

## 2026-11-05: Chạy tự động, bỏ CPU/RAM khỏi màn hình

**Đã làm:** bỏ CPU, RAM và thông tin máy khỏi phần hiển thị của cả 3 kịch bản; các số này vẫn lưu trong thư mục log. Thêm `run_all_scenarios.sh` chạy lần lượt 3 kịch bản, không cần thao tác.

**Kiểm tra:** chạy `run_all_scenarios.sh` trong terminal, không bấm phím nào, KB3 dùng `FHE_VAL_LIMIT=1`: KB1 đúng, 518,2 s; KB2 đúng 10/10, 1092,2 s; KB3 đúng 2/2. Tổng 37 phút 40 giây. `console.log` của cả 3 không còn CPU/RAM. 13 test Python đạt. Chưa chạy đủ 190 ảnh với log mới.

## 2026-11-05: Log cho lần chạy cuối, 3 kịch bản, hiển thị tiếng Anh

**Đã làm:**
- Script mới `scenario1_single.sh`, `scenario2_batch10.sh`, `scenario3_full190.sh`, `scenario_common.sh`, `scenario_tools.py`, `view_log.sh` và 12 test trong `test_scenario_tools.py`. Mỗi lần chạy có một thư mục riêng trong `/home/ubuntu/HE/final_run_logs/`, `latest` trỏ tới lần gần nhất.
- Mọi kịch bản đều lưu đủ: log server, các bước, tải máy theo thời gian, tải từng luồng, tải từng lõi, môi trường, kết quả, benchmark và `SUMMARY.md`. KB1 và KB2 lọc phần hiển thị bằng tiếng Anh cho video, KB3 hiện tiến độ theo batch.
- C++: gắn `[image NN]` vào dòng trace và đặt tên luồng `image-NN`. Phần tính toán không đổi.
- `run_full_val_staged.sh`: thêm `FHE_RUN_DIR`.
- Giữ nguyên `demo_*.sh` cũ. Các script này vẫn in tiếng Việt và không còn là cách chạy khuyến nghị.

**Kiểm tra trên máy thật:**

| Bài | Kết quả |
|---|---|
| Cùng bản mã, binary mới so với cũ | `md5` giống hệt (`07291470...`) |
| KB1 trong terminal, `DEMO_PAUSE=1` | Đạt, đúng, 515,6 s |
| KB2 chạy ngay sau KB1, bảng cập nhật tại chỗ | Đạt, đúng 10/10, 1090,4 s, RSS đỉnh lấy mẫu 20,0 GiB |
| KB3 trên 2 ảnh (`FHE_VAL_LIMIT=1`) | Đạt, đúng 2/2 |
| `view_log.sh` bảng điều khiển tmux | Tạo đủ 3 khung |

Chưa chạy đủ 190 ảnh với log mới. Chưa thử `--resume` của `scenario3_full190.sh`. Sau các bài trên chỉ sửa chữ hiển thị và bảng `threads`, có chạy lại test và kiểm tra cú pháp.

**Phát hiện và đính chính:** "16 ảnh × 2 luồng" và "10 ảnh × 3 luồng" trong các báo cáo trước không chính xác. OpenFHE 1.6.0 đặt `num_threads` trực tiếp nên bỏ qua `omp_set_num_threads`: log luồng cho thấy khoảng 7 luồng hoạt động mỗi ảnh khi chạy 10 ảnh. Với KB3, mỗi ảnh được ghim vào 2 CPU nhưng chạy nhiều luồng hơn số đó. Đặt `OpenFHEParallelControls.SetNumThreads(2)` làm bootstrap nhanh hơn khoảng 13% trong bài đo riêng (xem hướng 0 trong `tiem_nang.md`). Chưa đưa vào code.

## 2026-11-05: Hoàn thiện nhánh OpenFHE 1.6.0, chạy thử hai demo

**Lỗi tìm được khi chạy thử:** `demo_batch10.sh` chạy ngay sau `demo_single.sh` báo `batch_test.lock đang bị giữ`. Tiến trình `sleep` của bộ theo dõi CPU/RAM thừa hưởng file khóa nên giữ nó thêm tối đa 29 giây. Đã đóng khóa trong bộ theo dõi; chạy lại đúng thứ tự đó thì đạt.

**Đã sửa:**
- `demo_common.sh`, `demo_single.sh`, `demo_batch10.sh`: lỗi khóa, tiêu đề ghi đúng OpenFHE 1.6.0, dòng "Máy:" không còn lặp tên CPU, thời gian theo số đo thật.
- `FHEClient/src/main.cpp`: `generate_keys` từ chối experiment 2, 3, 4 với thông báo rõ ràng và không tạo thư mục rỗng. OpenFHE 1.6.0 từ chối tham số cũ của chúng vì logQP vượt bảng 128-bit. Chỉ thử tạo context: experiment 2 và 3 cần `dnum` từ 5, experiment 4 cần từ 3. Chưa chạy suy luận với các giá trị này.
- `run_full_val_staged.sh`: mặc định dùng `build-opt` nếu có, nếu không thì `build`. `run_config_test.sh` mặc định `build-opt`.
- `README.md`, `build.md`, README của client và server: hướng dẫn OpenFHE 1.6.0, `$OPENFHE_PREFIX`, khóa khoảng 28 GB. Chưa thử cài lại từ đầu theo hướng dẫn mới.

**Số đo (mỗi cấu hình một lần):**

| Demo | Suy luận | Kết quả | RSS đỉnh |
|---|---:|---|---:|
| 1 ảnh, 16 luồng có ghim (mặc định của demo) | 517,8 s | Đúng | 13,7 GiB |
| 1 ảnh, luồng mặc định | 526,8 s | Đúng | 13,7 GiB |
| 10 ảnh × 3 luồng | 1093,0 s (109,3 s/ảnh) | Đúng 10/10 | 20,4 GiB |

- Logit của 10 ảnh lệch tối đa 0,00035 so với lần chạy 190 ảnh, nên bản build sau khi đổi mặc định sang `tuned` cho kết quả như cũ trên 10 ảnh này.
- Bootstrap tham số mới ở 16384 slot (1 ảnh × 16 luồng, một lần đo): 13,8 bit, 11,3 s.
- Con số 456 s/ảnh trước đây đo tuần tự trong `infer_batch` trên 4 ảnh, nên có thể được lợi do các ảnh dùng chung lần nạp khóa (chưa kiểm chứng riêng). Suy luận một ảnh riêng lẻ là khoảng 518 s, tức nhanh hơn bản gốc khoảng 1,7 lần.

**Kiểm tra:** 6/6 test C++, test Python đạt. Bộ file đã đổi nằm trong commit mới nhất của nhánh `agent/openfhe-1.6`, sau tag `stable-v16-91.58`.

## 2026-11-05: Vòng tối ưu 3, nâng OpenFHE 1.6.0, chạy đủ 190 ảnh

**Lưu trữ:** bản cũ ở tag `stable-10x3-90.53` (`00f94f9`), vẫn nguyên trong `fhe-backend-main/fhe-backend-main`. Bản mới ở worktree riêng `/home/ubuntu/HE/fhe-v16`, nhánh `agent/openfhe-1.6`, tag `stable-v16-91.58`. Khóa của hai bản không dùng chung được.

**Kết quả 190 ảnh** (bắt đầu 00:26, xong khoảng 06:12 ngày 2026-11-05; `results/staged_full_val_20261105_002651/` trong worktree, log `logs/val190_v16.log`):

| Chỉ số | Bản cũ (1.0.4, 10×3) | Bản mới (1.6.0, 16×2) |
|---|---:|---:|
| Độ chính xác | 172/190 = 90,53% | **174/190 = 91,58%** |
| Handgun / Knife | 87/100, 85/90 | 89/100, 85/90 |
| Lỗi giải mã | 0 | 0 |
| Suy luận mỗi ảnh | 151,6 s | **105,4 s** |
| Tổng thời gian | khoảng 8 giờ 15 phút | **khoảng 5 giờ 45 phút** |
| Sai số logit so với bản rõ (TB / lớn nhất) | 0,160 / 0,443 | **0,043 / 0,175** |
| Ảnh lật so với bản rõ | 5 | **1** |
| RSS đỉnh | 25,0 GiB | 26,2 GiB |
| Swap tiến trình đỉnh | 455 MiB | 0 |
| logQP (giới hạn 128-bit theo bảng 1.6.0 là 1747) | 1757 | 1725 |

So từng ảnh với bản cũ: sửa đúng `2041_3`, `2042_0`, `2055_2`; sai mới `2078_0`. McNemar chính xác (3 và 1): p = 0,625, nên mức tăng 2 ảnh **chưa có ý nghĩa thống kê**. Mức giảm sai số logit thì rõ ràng hơn nhiều. 15/16 ảnh sai cũng sai ở mô hình bản rõ (175/190 = 92,11%), nên phần còn lại chủ yếu là giới hạn của mô hình.

**Từng hướng đã thử:**

| Hướng | Số đo | Quyết định |
|---|---|---|
| Giải phóng precomputation cũ (`m_bootPrecomMap`, `ClearBootstrapPrecom` ở 1.6.0) | RSS 4 ảnh 20,5 → 15,3 GiB, `md5` giống hệt | Giữ |
| 16 ảnh × 2 luồng trên 1.0.4 | 152 → 141,1 s/ảnh (dự đoán của công thức là 122 s), `md5` 10/10 | Giữ |
| Ghim mỗi ảnh vào lõi riêng (`FHE_WORKER_PIN=1`) | 141,1 → 138,4 s/ảnh (−1,9%, một lần đo), `md5` 16/16 | Giữ |
| Huge pages (`transparent_hugepage=always`) | 138,4 → 138,2 s/ảnh | Bỏ, đã trả cài đặt về `madvise` |
| clang-18 trên 1.0.4 | Bootstrap 67 → 62 s, 79 → 74 s | Bỏ, xem dòng dưới |
| clang-18 trên 1.6.0 | Bootstrap khi chạy song song 49–53 s so với 43 s của gcc; xoay nhanh hơn, nhân plaintext chậm hơn | Bỏ, giữ gcc. Không chạy trên mạch đầy đủ |
| OpenFHE 1.6.0 (bài đo riêng, 16 ảnh × 2 luồng, `dnum=3`) | Bootstrap 66 → 43 s và 79 → 55 s; xoay 0,168 → 0,076 s; nhân plaintext 0,0086 → 0,0021 s; ReLU 4,3 → 2,2 s | Giữ |
| `SPARSE_ENCAPSULATED` thay `SPARSE_TERNARY` | Chính xác bootstrap (`firstMod` 52, scale 48): 9,0 → 10,3 bit | Giữ |
| Tăng riêng `firstMod` (#19) | 52 → 54 cho kết quả kém hơn (10,4 → 9,0 bit), 58 báo lỗi | Bỏ |
| Tăng scale: `firstMod` 56, scale 52, `dnum=4` | 10,9 → khoảng 15 bit, gần như không tốn thêm thời gian | Giữ |
| Bộ scale ReLU mới (`FHE_RELU_SCALES=tuned`, 0,80 / max tập train) | Trên 16 ảnh khó: sai số logit 0,110 → 0,055, cùng 104,5 s/ảnh | Giữ, là mặc định trên nhánh mới |

**Bài kiểm tra trên 1.6.0:** 4 ảnh tuần tự 456 s/ảnh, 4 ảnh cùng lúc 164 s/ảnh, `md5` 4/4 giống hệt. 6/6 test C++ đạt.

**Phát hiện:**
- Trong 18 ảnh bản cũ đoán sai, 14 ảnh do chính mô hình bản rõ cũng sai, chỉ 4 ảnh do FHE lật.
- Dải pre-ReLU đo lại: tập train 1,907, tập val 1,388, khớp lần mô phỏng trước. Con số 2,264 trong `build.md` không xuất hiện với checkpoint này.
- Bản cũ có logQP 1757: đạt theo bảng 1.0.4 (1772) nhưng vượt bảng 1.6.0 (1747). 1.6.0 từ chối bộ tham số đó.
- Bộ scale gốc có `s·max` vượt miền [−1, 1] trên tập train (1,576 × 0,76 = 1,20 ở `layer2.1.conv1`).
- `malloc_trim` không có tác dụng khi dùng tcmalloc; đã thêm gọi `MallocExtension_ReleaseFreeMemory`.

**Hạn chế còn lại:** mỗi cấu hình một lần chạy, chưa biết dao động; bộ scale chỉ hiệu chỉnh trên tập train nhưng chọn bộ cuối dùng 16 ảnh của tập val (theo sai số logit, không theo độ chính xác); chưa có tập test độc lập; RSS đỉnh 26,2 GiB trên 31,3 GiB (ghi trước đây là "27,5 GB trên 31 GB", trộn hai đơn vị) nên máy ít RAM hơn phải giảm số ảnh cùng lúc; `SPARSE_ENCAPSULATED` vẫn không phải phân bố của HE standard (chỉ `UNIFORM_TERNARY` khớp).

## 2026-11-03: Chạy đủ 190 ảnh trên bản tối ưu (10 ảnh cùng lúc)

**Cấu hình:** `FHE_SERVER_BUILD=build-opt FHE_IMAGE_PARALLEL=10 bash ./run_full_val_staged.sh 10 1`, keyset 1, 19 batch × 10 ảnh, 3 luồng OpenMP mỗi ảnh. Bắt đầu 04:33, xong khoảng 12:48 ngày 2026-11-03 (khoảng 8 giờ 15 phút cả mã hóa, nạp khóa và giải mã). Kết quả: `FHEBatchTest/results/staged_full_val_20261103_043353/`, log `logs/val190_parallel10.log`.

**Kết quả:**
- 190/190 giải mã được, 0 lỗi giải mã, 190 dòng `results.csv` đều `ok`.
- **Độ chính xác 172/190 = 90,53%** (Wilson 95%: 85,52% đến 93,92%). Handgun 87/100 (87,00%), Knife 85/90 (94,44%). Trùng con số 90,53% mà tác giả báo cáo; chưa so từng ảnh với kết quả của tác giả hay của bản gốc, nên chưa biết các ảnh sai có giống nhau không.
- Suy luận trung bình 151,6 s mỗi ảnh (151,6 theo benchmark, 152,4 theo script), mỗi batch khoảng 1510–1535 s, đều qua 19 batch, không chậm dần.
- RAM đỉnh 26,2 GB (RSS); swap tiến trình đỉnh 466 MB, 16 trong 19 batch swap 0. CPU tiến trình trung bình 55,7%.
- Tổng nạp khóa và ngữ cảnh 1085 s (khoảng 1,4% thời gian), vào/ra file bản mã 787 s.

**Lưu ý đọc báo cáo:** bảng "Time by operation" của `benchmark_summary.md` cộng thời gian từng phép toán của 10 ảnh chạy chồng nhau, nên cột "% of inference" vượt 100% (bootstrap 629%) và không dùng được làm tỉ lệ thời gian thực. Chỉ dùng cột giây mỗi ảnh để so sánh các phép toán với nhau (bootstrap 954 s, nhân plaintext 168 s, xoay 137 s, kích hoạt 82 s, mã hóa plaintext 55 s) và biết rằng đây là thời gian khi các ảnh khác đang chạy cùng.

**Chưa làm:** so từng ảnh với bản gốc hoặc mô hình không mã hóa; ảnh sai đầu tiên là `Handgun/2002_0.png`. Dao động giữa các lần chạy lại chưa đo.

## 2026-11-03: Đo thật song song giữa các ảnh, số luồng, 10 ảnh một lúc, kiểm tra 20 ảnh

**Commit:** ghi chép và hai script mới `run_workers_sweep.sh`, `run_ten_parallel.sh` (mã chương trình không đổi so với `441dd5f`). Mục bên dưới viết trước khi đo; số đo thật nằm ở đây.

**Máy:** Xeon E5-2696 v4, 32 vCPU, 31 GB RAM, không GPU (OpenFHE 1.0.4 chỉ chạy CPU), build `build-opt` (NATIVEOPT+TCM), keyset 1. Mỗi cấu hình chạy một lần.

**1. Số luồng và ghim luồng (1 ảnh, `run_thread_sweep.sh`):** mọi cấu hình cho `md5` đầu ra giống nhau.

| Cấu hình | Giây | So với mặc định |
|---|---:|---:|
| mặc định (32) | 761,5 | — |
| 32 luồng | 760,2 | −0,2% |
| 24 luồng | 710,5 | −6,7% |
| 16 luồng | 713,0 | −6,4% |
| 12 luồng | 752,9 | −1,1% |
| 16 luồng, ghim | 684,5 | −10,1% |
| 12 luồng, ghim | 718,6 | −5,6% |

**2. Nhiều ảnh cùng lúc trên cùng 4 ảnh (`FHE_IMAGE_PARALLEL`), so `md5` với bản tuần tự: cả 4 ảnh giống hệt ở 2, 3 và 4 ảnh cùng lúc.**

| Ảnh cùng lúc | Tổng (giây) | Mỗi ảnh | So với tuần tự | RSS đỉnh | Swap |
|---|---:|---:|---:|---:|---:|
| 1 | 2830 | 707 | — | 18,7 GiB | 0 |
| 2 | 1531 | 383 | 1,85x | 19,9 GiB | 0 |
| 3 | 1600 | 400 | 1,77x | 19,7 GiB | 0 |
| 4 | 964 | 241 | 2,94x | 20,5 GiB | 0 |

3 ảnh không tốt hơn 2 ảnh, vì 4 ảnh chia 3 luồng nên một ảnh chạy riêng ở lượt thứ hai (lý do hợp lý, chưa kiểm chứng riêng).

**3. 10 ảnh cùng lúc (`run_ten_parallel.sh`, 3 luồng OpenMP mỗi ảnh):** 1524,7 s, tức 152 s mỗi ảnh (4,65x so với 707 s). 4 ảnh đầu `md5` giống hệt bản tuần tự; 6 ảnh mới không có bản đối chiếu. RSS đỉnh 24,65 GiB, toàn máy đỉnh 26,8 GB, swap tiến trình đỉnh 262 MB, swap toàn máy đỉnh 618 MB. CPU tiến trình trung bình 55,6% (đỉnh 72%). Số trang đổi vào/ra swap chưa trích được.

**4. Kiểm tra 20 ảnh (`run_full_val_staged.sh 10 1`, `FHE_VAL_LIMIT=10 FHE_IMAGE_PARALLEL=10`, 2 batch):**
- 20/20 giải mã được, 0 lỗi giải mã, đúng 19/20 (95,00%): Handgun 9/10, Knife 10/10. Ảnh sai là `Handgun/2002_0.png` (logit handgun −2,03, knife 2,03). Mẫu 20 ảnh quá nhỏ để kết luận về độ chính xác tổng; chưa so với nhãn của bản gốc trên ảnh này.
- Batch 1: 1508,0 s, batch 2: 1514,5 s, trung bình 152,0 s mỗi ảnh. Hai batch gần như bằng nhau, nên nạp khóa lặp lại giữa batch không làm chậm thêm. RSS đỉnh 24,9 GiB; swap tiến trình 0; CPU trung bình 55,8%.
- Chưa kiểm tra liệu `2002_0.png` cũng bị đoán sai bởi bản gốc (không FHE) hay bản `baseline`; cần so để biết lỗi do FHE hay do mô hình.

**Chưa kiểm chứng / hạn chế:**
- Mỗi cấu hình một lần, chưa biết dao động. 12–14 ảnh cùng lúc, số luồng mỗi ảnh khác 3, và 16 luồng ghim dùng cùng song song chưa thử (ghim cấm kết hợp với song song).
- Ước tính 190 ảnh với 152 s mỗi ảnh khoảng 8 giờ, chưa chạy. Mức 90,53% chưa xác nhận lại trên bản tối ưu.

## 2026-11-02: Song song giữa các ảnh trong batch, timeline CPU/RAM, script sweep (chưa chạy)

**Commit:** `441dd5f` (nhánh `agent/benchmark-and-rotation-cleanup`).

**Trạng thái: đã code và build, KHÔNG chạy suy luận FHE.** Theo yêu cầu của bạn, các lệnh chạy nằm trong `/home/ubuntu/HE/lenh-chay.md`. Chưa có số đo tốc độ nào của thay đổi này.

**Đã làm:**
- `FHEServer/src/ParallelImages.h` (mới): `FHE_IMAGE_PARALLEL=n` chạy n ảnh của mỗi stage `infer_batch` cùng lúc trên các luồng riêng, dùng chung context và khóa đã nạp. Mỗi luồng gọi `omp_set_num_threads(FHE_INNER_THREADS)` (mặc định tổng luồng / n) để tránh tranh chấp. Mặc định n = 1 là vòng lặp tuần tự như cũ, nên không đổi hành vi nếu không đặt biến.
- `main.cpp`: mọi vòng lặp stage đi qua `runStage`, ghi `stage_wall_seconds.*` và `stage_image_seconds_sum.*` vào metadata, in tốc độ tăng của từng stage. Mỗi ảnh vẫn chạy đúng chuỗi phép toán cũ.
- `ConvolutionHelpers.h`: `KeyedCache` có mutex (bộ dựng chạy ngoài khóa, giá trị lưu đầu tiên thắng).
- `Profiler.{h,cpp}`: tập khóa xoay đổi từ `thread_local` sang toàn tiến trình (nếu không, luồng worker sẽ thấy rỗng); thêm bộ lấy mẫu nền ghi `fhe-benchmark-timeline.csv` (CPU tiến trình, CPU toàn máy, RSS, số luồng, tên stage) theo `FHE_TIMELINE_SECONDS` (mặc định 5), kèm `timeline_mean_process_cpu_percent` trong metadata. Chế độ `infer` một ảnh cũng gắn nhãn stage.
- `run_full_val_staged.sh`: thêm `FHE_SERVER_BUILD` (chọn `build-opt`), `FHE_IMAGE_PARALLEL`, `FHE_INNER_THREADS`, `FHE_TIMELINE_SECONDS`, `FHE_SYSMON`; ghi `benchmark/system-info.txt`, `benchmark/vmstat.log` và `timeline-summary.txt`; từ chối `FHE_OMP_PIN=1` cùng `FHE_IMAGE_PARALLEL>1` (libgomp xếp các nhóm luồng chồng lên cùng lõi).
- Script mới: `run_thread_sweep.sh` (một ảnh, nhiều cấu hình luồng và ghim, so md5), `run_parallel_check.sh` (cùng bản mã chạy tuần tự rồi song song, so md5 từng kết quả), `summarize_timeline.py`.

**Kiểm tra đã làm (không phải suy luận FHE):**
- Đọc mã OpenFHE 1.0.4: `EvalBootstrap` chỉ `find` trên `m_bootPrecomMap` (không ghi), các `#pragma omp parallel for` không cố định số luồng nên theo `omp_set_num_threads` của luồng gọi, `MorphPlaintext` sao chép phần tử plaintext. Đây là đọc mã, không phải bằng chứng đầy đủ về an toàn đa luồng.
- `FHEServerParallelImagesTest` (mới): 12 ảnh trên context CKKS nhỏ, 4 luồng × 2 luồng OpenMP, dùng chung cache plaintext, `kernelRotations`, `accumulateChannel`: ciphertext nối tiếp bit-identical với bản tuần tự (0/12 khác). Lặp 30 lần: 0 lỗi. Cũng kiểm tra pool luồng, truyền ngoại lệ, cấu hình biến môi trường.
- `ctest`: 6/6 đạt trên cả `build` và `build-opt`. `ProfilerSmokeTest` mở rộng kiểm tra file timeline. 10 test Python đạt.

**Chưa kiểm tra / rủi ro còn lại:**
- Chưa chạy bootstrap, ReLU hay giải tuần tự trên khóa thật với nhiều luồng; test nhỏ không bao gồm bootstrap. `run_parallel_check.sh` là bước kiểm tra thật (so md5).
- Chưa biết CPU còn trống bao nhiêu, nên chưa biết song song có lợi không. Có thể bằng 0 hoặc chậm hơn.
- RAM: mỗi ảnh chạy thêm giữ thêm bản mã tạm; ước tính khoảng 1–2 GB mỗi ảnh, chưa đo. Máy có 31 GB.
- Thời gian từng ảnh trong `results.csv` khi chạy song song là thời gian thực trong lúc ảnh khác chạy cùng, không so trực tiếp với chạy tuần tự.

## 2026-11-02: OpenFHE tối ưu (#3)

**Commit:** `HEAD` của nhánh (sửa `tools/build_openfhe.sh`: thêm liên kết `libtcmalloc.so`).

**Đã làm:**
- Cài `autoconf`, `automake`, `libtool` (ghi trong `requirements.md`).
- Build OpenFHE v1.0.4 với `WITH_NATIVEOPT=ON` và `WITH_TCM=ON` vào `/home/ubuntu/HE/openfhe-optimized`, tách riêng với bản trong `/usr/local`.
- Build `FHEServer` (cùng mã nguồn bản tối ưu) vào `FHEServer/build-opt`, đã kiểm tra bằng `ldd` là dùng đúng thư viện mới và tcmalloc. 5/5 test đạt.
- Khóa của bản OpenFHE thường dùng lại được, không sinh lại.

**Lỗi gặp và cách xử lý:** link `FHEServer` báo `cannot find -ltcmalloc`, vì OpenFHE xuất tên `tcmalloc` nhưng chỉ cài `libtcmalloc_minimal`. Đã thêm liên kết vào script.

**Kết quả đo (cùng ảnh, cùng ciphertext, tắt profile, chạy tuần tự):**

| Cấu hình | Wall (giây) | Trung bình | So với bản gốc |
|---|---|---:|---:|
| Bản gốc (`babcf36`), OpenFHE thường | 885, 894 | 890 | — |
| Bản tối ưu, OpenFHE thường | 849, 857, 856 | 854 | −4,0% |
| Bản tối ưu, **OpenFHE NATIVEOPT+TCM** | 762, 770 | **766** | **−13,9%** |

- Riêng OpenFHE tối ưu nhanh hơn bản tối ưu thông thường 10,3%.
- CPU trung bình 1.570% (so với 1.407%), RAM đỉnh 19,6 GB (so với 19,9 GB).

**Logit (trung bình 30 lần giải mã):** run 1 là Handgun 4,48270 / Knife −4,47693; run 2 là 4,48280 / −4,47689. Lệch bản rõ khoảng 0,108, lệch bản gốc khoảng 0,0015 và bản tối ưu thông thường khoảng 0,0026.

**Giới hạn và cảnh báo:**
- Chỉ 2 lần chạy, 1 ảnh, 1 máy.
- Chưa tách được phần đóng góp của `NATIVEOPT` và của `TCM`.
- `NATIVEOPT` dùng cờ biên dịch riêng cho CPU của máy build, nên **phải build lại OpenFHE khi đổi máy** (bạn vừa đổi host một lần).
- Chưa kiểm tra `malloc_trim` có tác dụng với tcmalloc không.

## 2026-11-02: Đo 1 ảnh trên máy mới và kiểm tra độ lệch logit

**Commit:** không có thay đổi code.

**Máy:** Intel Xeon E5-2696 v4 @ 2,2 GHz, 32 vCPU, 31 GB RAM, VMware, không có AVX-512 (khác máy hôm qua: E5-2620 v4, 16 vCPU). Số đo của hai máy không so được với nhau.

**Cách đo:** cùng ảnh `Handgun/2001_0.png`, cùng `input.bin`, cùng keyset, chạy `FHEServer infer`.

| | Bản gốc (`babcf36`) | Bản tối ưu (`3615dcc`) |
|---|---:|---:|
| Thời gian (wall) | 885 giây | 849 giây (có bật profile) |
| FHE circuit | 856 giây | 818 giây |
| CPU trung bình | 1.370% | 1.407% |
| RAM đỉnh | 20,3 GB | 19,9 GB |

**Chạy lặp (cùng ảnh, cùng ciphertext, tắt profile, chạy tuần tự từng lần):** `run_repeats.sh`, kết quả ở `/home/ubuntu/HE/repeats/`.

| Lần chạy | Wall (giây) | FHE circuit |
|---|---:|---:|
| Bản gốc 1 | 885 | 14:16 |
| Bản gốc 2 | 894 | 14:25 |
| Bản tối ưu 1 (bật profile) | 849 | 13:38 |
| Bản tối ưu 2 | 857 | 13:50 |
| Bản tối ưu 3 | 856 | 13:47 |

- Trung bình bản gốc 890 giây, bản tối ưu 854 giây (độ lệch chuẩn 4 giây): **nhanh hơn 4,0%, tức khoảng 36 giây/ảnh**.
- Dao động giữa các lần chạy chỉ khoảng 0,5%, nhỏ hơn nhiều so với mức chênh lệch.
- Bật profile không làm chậm thêm: lần bật profile (849) không chậm hơn hai lần tắt (857 và 856).
- Giới hạn: chỉ 1 ảnh, 1 ciphertext, 1 máy; chỉ 2 lần chạy cho bản gốc.

**Phát hiện: giải mã không xác định là do thiết kế.** OpenFHE 1.0.4 cộng nhiễu Gauss khi giải mã (`ckkspackedencoding.cpp:480`) để chống khôi phục khóa. Muốn so logit phải giải mã nhiều lần rồi lấy trung bình.

**Độ lệch logit, trung bình 30 lần giải mã mỗi file:**

| | Handgun | Knife |
|---|---:|---:|
| Bản rõ (PyTorch) | 4,37497 | −4,36954 |
| Bản gốc | 4,48416 | −4,47806 |
| Bản tối ưu | 4,48010 | −4,47427 |
| Gốc − bản rõ | +0,10919 | −0,10852 |
| Tối ưu − bản rõ | +0,10513 | −0,10473 |
| Tối ưu − gốc | −0,00406 | +0,00379 |

- Chênh lệch giữa hai bản (0,004) khác nhiễu giải mã (sai số chuẩn 0,00014), nên đây là khác biệt thật nhưng rất nhỏ.
- Nó nhỏ hơn khoảng 25 lần so với sai số vốn có của FHE so với bản rõ (khoảng 0,105–0,109, chủ yếu do đa thức xấp xỉ ReLU).
- Chỉ thử trên 1 ảnh, chưa đủ để nói về độ chính xác trên cả tập.

## 2026-11-01 17:15 UTC: Số đo đầu tiên, dừng đối chứng để nâng cấp máy

**Commit:** không có thay đổi code.

**Đã làm:** dừng theo yêu cầu của bạn khi lượt `candidate` mới chạy khoảng 6 phút. **Chưa có số đo cho bản tối ưu.** Kết quả lượt bản gốc nằm ở `/home/ubuntu/HE/ab-runs/round1/baseline/`.

**Kết quả đo thật, bản `baseline-metrics`, batch 2 ảnh, 16 vCPU Xeon E5-2620 v4:**

| Chỉ số | Giá trị |
|---|---|
| Dự đoán | Đúng 2/2, lỗi giải mã 0 |
| Thời gian | 3.916 giây cả batch; FHE circuit 1.880–1.922 giây/ảnh |
| Nạp khóa và context | 114,8 giây cả batch |
| RAM đỉnh, swap | 20,2 GB, 0 |
| CPU trung bình | 819% trên 16 luồng |

| Phép toán | Tổng (giây) | % thời gian |
|---|---:|---:|
| Bootstrap | 2.028,8 | 51,8 |
| Nhân plaintext | 711,9 | 18,2 |
| Xoay thường | 432,2 | 11,0 |
| ReLU | 239,7 | 6,1 |
| Encode | 201,5 | 5,1 |
| Nạp khóa và context | 114,8 | 2,9 |
| `EvalAddMany` | 93,2 | 2,4 |
| Fast rotation | 43,2 | 1,1 |

**Level đo được:** bootstrap trả về level 14; downsample layer 2 từ 15 lên 21, layer 3 từ 15 lên 20. Khớp với số level đếm tay.

**Khi chạy lại:** dùng thư mục output mới, chạy lại cả bản gốc vì máy đã đổi. Xem lệnh trong `fhe-optimization-context.md`, mục 11.

## 2026-11-01 15:52 UTC: Tối ưu ít rủi ro và giải phóng bộ nhớ

**Commit:** `f78113b`, `3615dcc`

**File:** `FHEServer/src/FHEController.{h,cpp}`, `FHEServer/src/ConvolutionHelpers.h` (mới), `FHEServer/tests/ConvolutionHelpersTest.cpp` (mới), `FHEServer/CMakeLists.txt`, `tools/build_openfhe.sh` (mới)

**Đã làm:**
- **#7, phép xoay trùng:** mỗi convolution từ 1 precompute + 8 fast + 4 xoay thường, còn 3 precompute + 8 fast. Đã áp dụng cho `convbn_initial`, `convbn`, `convbn2`, `convbn3`, `convbn1632sx`, `convbn3264sx`.
- **#7, vòng lặp kênh:** bỏ phép xoay cuối cùng trùng một chu kỳ đầy đủ. Áp dụng thêm cho `convbn1632dx`, `convbn3264dx`.
- **#9, `encrypt({0})`:** bỏ cả 4 chỗ trong downsample.
- **#9, cache plaintext:** mask và scalar được cache theo level và số slot, xóa cùng lúc với khóa xoay. Đã đọc mã nguồn 1.0.4: `EvalMult` chép plaintext nên dùng chung an toàn.
- **#11:** gọi `malloc_trim(0)` sau khi xóa khóa. Không xóa được dữ liệu bootstrap cũ vì `m_FHE` là `protected`.
- **#3:** thêm script build OpenFHE theo 2 cấu hình, chưa chạy cấu hình tối ưu.

**Lệch so với plan:** #7 và #9 chung một commit vì cùng sửa một file, nên số đo chỉ cho biết tác dụng gộp.

**Kiểm tra:** `ctest` đạt 5/5. Test mới so 9 ciphertext và vòng lặp kênh với bản rõ, sai số tuyệt đối lớn nhất 3,0e-10.

**Kết quả đo:** chưa đo. Đang chờ khóa để chạy đối chứng.

## 2026-11-01 15:45 UTC: Đo benchmark

**Commit:** `6ae41b4` (tag `baseline-metrics`)

**File:** `FHEServer/src/BenchmarkReport.{h,cpp}` (mới), `FHEServer/src/Profiler.{h,cpp}`, `FHEServer/src/main.cpp`, `FHEServer/src/FHEController.{h,cpp}`, `FHEServer/tests/ProfilerSmokeTest.cpp`, `FHEBatchTest/aggregate_benchmark.py` (mới), `FHEBatchTest/test_aggregate_benchmark.py` (mới), `FHEBatchTest/run_ab_smoke.sh` (mới), `FHEBatchTest/run_full_val_staged.sh`

**Đã làm:**
- Khi đặt `FHE_PROFILE=1` hoặc `FHE_PROFILE_DIR`, server xuất thêm `fhe-benchmark.json`, `fhe-benchmark.md`, `fhe-benchmark-images.csv`, `fhe-benchmark-resources.csv`.
- `aggregate_benchmark.py` tổng hợp cả lần chạy và so với baseline; từ chối so sánh nếu khác máy, keyset hoặc tập ảnh.
- `run_full_val_staged.sh` tự bật profile theo batch, thêm `FHE_VAL_LIMIT`, `FHE_RUN_PROFILE`, `FHE_BASELINE_RUN`, `FHE_OMP_THREADS`, `FHE_OMP_PIN`.
- `run_ab_smoke.sh` chạy 2 binary trên cùng ciphertext.
- Không đổi các báo cáo và file TSV cũ.

**Kiểm tra:** `ctest` đạt 4/4; `unittest` của aggregate đạt 10/10.

**Kết quả đo:** chưa đo.

## 2026-11-01 15:45 UTC: Sửa đường dẫn script export

**Commit:** `ccf271d`

**File:** `LowMemoryFHEWeaponResNet20_v1/export_weapon_weights.py`

**Đã làm:** đường dẫn notebook bị ghi cứng `/root/HE/...` khiến script lỗi trên máy này, đổi sang đường dẫn tương đối theo dự án.

**Kiểm tra:** export ra 6.315 file, khớp với README.

## 2026-11-01 15:30 UTC: Bản gốc

**Commit:** `babcf36` (tag `baseline`)

**Đã làm:** `git init` cục bộ và commit mã nguồn chưa sửa. Ảnh dataset và `*.pt` được loại qua `.git/info/exclude`. Môi trường đã cài: xem `requirements.md`.
