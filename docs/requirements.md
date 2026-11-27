# Những gì đã cài trên máy

Cập nhật: 2026-11-05. Máy hiện tại: Ubuntu 24.04, 32 vCPU Intel Xeon E5-2696 v4, 31 GiB RAM, không có AVX-512, không có GPU. Khi bắt đầu dự án máy là 16 vCPU E5-2620 v4.

## Gói hệ thống (apt)

| Gói | Phiên bản | Dùng để |
|---|---|---|
| `build-essential` | 12.10ubuntu1 | g++ 13.3.0, make |
| `cmake` | 3.28.3 | Build OpenFHE và dự án |
| `libomp-dev` | 18.0 | OpenMP |
| `python3-venv` | 3.12.3 | Tạo môi trường Python |
| `jq` | 1.7.1 | Đọc JSON trong script CICD |

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake libomp-dev python3-venv jq
```

## OpenFHE

- **Phiên bản:** v1.0.4 (commit `a741533`), cấu hình mặc định theo `build.md`
- **Mã nguồn:** `/home/ubuntu/HE/openfhe-development` (181 MB)
- **Cài vào:** `/usr/local`

```bash
cd /home/ubuntu/HE
git clone --branch v1.0.4 --depth 1 https://github.com/openfheorg/openfhe-development.git
cmake -S openfhe-development -B openfhe-development/build \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local
cmake --build openfhe-development/build --parallel 16
sudo cmake --install openfhe-development/build
```

## Python

- **Môi trường:** `/home/ubuntu/HE/.venv-fhe` (1,1 GB), Python 3.12.3
- **Chỉ cần cho:** export trọng số từ checkpoint. `aggregate_benchmark.py` chỉ dùng thư viện chuẩn.

| Gói | Phiên bản |
|---|---|
| `torch` | 2.15.0+cpu |
| `torchvision` | 0.29.2+cpu |
| `numpy` | 2.5.4 |
| `pillow` | 13.0.0 |
| `tqdm` | 4.70.1 |

```bash
python3 -m venv /home/ubuntu/HE/.venv-fhe
/home/ubuntu/HE/.venv-fhe/bin/pip install torch==2.15.0 torchvision==0.29.2 \
  --index-url https://download.pytorch.org/whl/cpu
/home/ubuntu/HE/.venv-fhe/bin/pip install numpy==2.5.4 pillow==13.0.0 tqdm==4.70.1
```

## Dữ liệu sinh ra khi chạy (không commit)

Đường dẫn tính từ `fhe-backend-main/fhe-backend-main/`.

| Thứ | Đường dẫn | Dung lượng |
|---|---|---|
| Trọng số export | `LowMemoryFHEWeaponResNet20_v1/weights/`, bản sao ở `FHEBackend-batch-limit/FHEServer/weights/` | 1,3 GB mỗi nơi |
| Keyset experiment 1 | `FHEBackend-batch-limit/FHEClient/keys_exp1/` | khoảng 23 GB theo `build.md` |
| Bản build để đối chứng | `/home/ubuntu/HE/fhe-baseline-build` | 404 MB, cộng liên kết tới trọng số và khóa |

Tuyệt đối không chép `secret-key.txt` sang phía server.

## Tùy chọn: bản OpenFHE tối ưu (#3)

Chỉ cần khi so sánh build tối ưu. Cần thêm các gói để build tcmalloc:

```bash
sudo apt-get install -y autoconf automake libtool
FHEBackend-batch-limit/tools/build_openfhe.sh --profile optimized \
  --source /home/ubuntu/HE/openfhe-development --prefix /home/ubuntu/HE/openfhe-optimized
```

Đã cài ngày 2026-11-02:

| Gói | Phiên bản |
|---|---|
| `autoconf` | 2.71-3 |
| `automake` | 1.16.5 |
| `libtool` | 2.4.7 |

Bản build tối ưu cài ở `/home/ubuntu/HE/openfhe-optimized` (xem `.logs/openfhe-optimized.log`). Đây là build riêng, không thay thế bản trong `/usr/local`. Khi chạy dùng `LD_LIBRARY_PATH=/home/ubuntu/HE/openfhe-optimized/lib`.

## Vòng tối ưu 3 (2026-11-04)

| Thành phần | Cách cài | Ghi chú |
|---|---|---|
| `clang-18`, `libomp-18-dev` | `apt-get install -y clang-18 libomp-18-dev` | Chỉ dùng để thử; bản cuối vẫn build bằng GCC 13.3 |
| OpenFHE v1.6.0 | `git clone --depth 1 --branch v1.6.0 https://github.com/openfheorg/openfhe-development.git /home/ubuntu/HE/openfhe-v1.6.0`, build `-DWITH_NATIVEOPT=ON -DWITH_TCM=ON`, cài vào `/home/ubuntu/HE/openfhe-1.6.0-gcc` | Bản dùng cho cấu hình cuối |
| OpenFHE v1.6.0 (clang) | Cùng nguồn, cài vào `/home/ubuntu/HE/openfhe-1.6.0-clang` | Chỉ để so sánh |
| OpenFHE v1.0.4 (clang) | Từ `/home/ubuntu/HE/openfhe-development`, cài vào `/home/ubuntu/HE/openfhe-1.0.4-clang` | Chỉ để so sánh |
| `tmux` 3.4 | Có sẵn trên máy | Tùy chọn: chạy lần cuối không bị dừng khi đóng terminal, bảng điều khiển của `view_log.sh` |

Khóa của OpenFHE 1.6.0 nằm riêng trong `/home/ubuntu/HE/fhe-v16/FHEBackend-batch-limit/FHEClient/keys_exp1` (khoảng 27 GB), không dùng chung với khóa 1.0.4.

## Chỉnh sửa đồ án Word (2026-11-06)

| Gói | Dùng để |
|---|---|
| `libreoffice-writer`, `libreoffice-math`, `fonts-liberation`, `fonts-dejavu-core` | Chuyển bản sửa sang PDF để kiểm tra bố cục và công thức |
| `poppler-utils` | `pdftotext`, `pdftoppm` đọc số trang và ảnh trang |
| `python3-lxml`, `python3-defusedxml` | Chỉnh `document.xml` và chạy công cụ của skill docx |

```bash
sudo apt-get install -y --no-install-recommends libreoffice-writer libreoffice-math fonts-liberation fonts-dejavu-core poppler-utils python3-lxml python3-defusedxml
```

Một lần mình đã cố cài trình duyệt Playwright để chụp trang, bị dừng và không dùng nữa; nó chỉ ghi vào thư mục tạm.

## Trang web mô phỏng kịch bản 1 (2026-11-08)

**Trang web không cần cài thêm gói nào.** Backend dùng thư viện chuẩn của Python 3.12 cộng Pillow 13.0.0 và (cho bước đối chiếu bản rõ) torch, torchvision đã có sẵn trong `/home/ubuntu/HE/.venv-fhe`. Giao diện là HTML, CSS, JS thuần.

Chỉ để kiểm thử giao diện (không thuộc dự án, nằm trong thư mục tạm của phiên làm việc, xóa được):

| Gói | Cách cài | Dùng để |
|---|---|---|
| `playwright` 1.64.1 và Chromium headless shell (khoảng 120 MiB) | venv riêng trong thư mục tạm; `pip install playwright`, `playwright install chromium` | Điều khiển trình duyệt, chụp màn hình trang web |
| Thư viện hệ thống `libatk1.0-0t64`, `libatk-bridge2.0-0t64`, `libatspi2.0-0t64`, `libxcomposite1`, `libxdamage1`, `libxfixes3`, `libgbm1`, `libasound2t64`, `libxi6` | `apt-get download` rồi `dpkg -x` vào thư mục tạm, trỏ `LD_LIBRARY_PATH` tới đó. **Không cài vào hệ thống** | Chromium cần các thư viện này để chạy |

