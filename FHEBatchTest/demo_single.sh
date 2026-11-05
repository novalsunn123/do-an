#!/usr/bin/env bash
set -Eeuo pipefail
# Demo kịch bản 1: một ảnh đi qua toàn bộ đường mã hóa -> tính trên bản mã -> giải mã.
# Cách dùng:  ./demo_single.sh [Handgun/2001_0.png | đường dẫn ảnh]
# Biến tùy chọn: DEMO_PAUSE=1 (chờ Enter giữa các cảnh), DEMO_DELAY=<giây>, FHE_SERVER_BUILD,
#                DEMO_TUNED=0 để dùng cấu hình luồng mặc định thay vì 16 luồng có ghim.
# Thời gian chạy khoảng 11-13 phút (số đo: 684-761 giây tùy cấu hình luồng).

source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/demo_common.sh"

IMAGE_ARG="${1:-Handgun/2001_0.png}"
if [[ -f "$IMAGE_ARG" ]]; then IMAGE="$IMAGE_ARG"; else IMAGE="$DATASET/$IMAGE_ARG"; fi
[[ -f "$IMAGE" ]] || die "không thấy ảnh: $IMAGE"
TRUE_CLASS="$(basename -- "$(dirname -- "$IMAGE")")"
OUT="$SCRIPT_DIR/results/demo_single_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"

clear || true
bold "DEMO: Phân loại ảnh Handgun/Knife trên dữ liệu được mã hóa hoàn toàn (CKKS, OpenFHE 1.0.4, ResNet-20)"
check_environment
echo "  Máy: $(lscpu | awk -F: '/Model name/ {gsub(/^ +/,"",$2); print $2}'), $(nproc) luồng, $(awk '/MemTotal:/ {printf "%.0f", $2/1048576}' /proc/meminfo) GiB RAM"
pause

scene 1 "Ảnh đầu vào"
echo "  Ảnh: $IMAGE"
echo "  Nhãn thật: $TRUE_CLASS"
file "$IMAGE" | sed 's/^/  /'
pause

scene 2 "Client mã hóa ảnh"
show_security_split
start=$(date +%s.%N)
(cd "$BACKEND/FHEClient/build"; ./FHEClient encrypt "$KEYSET" "$IMAGE" "$OUT/input.bin") 2>&1 | sed 's/^/  /'
end=$(date +%s.%N)
stamp "Mã hóa xong sau $(awk -v a="$start" -v b="$end" 'BEGIN{printf "%.2f", b-a}') s"
echo "  File bản mã: $(du -h "$OUT/input.bin" | cut -f1), nội dung 64 byte đầu (không đọc được):"
head -c 64 "$OUT/input.bin" | xxd | sed 's/^/    /'
pause

scene 3 "Server tính toán trực tiếp trên bản mã (không bao giờ thấy ảnh)"
note "Mạng ResNet-20 gồm 19 ReLU (xấp xỉ đa thức) và 21 lần bootstrap để làm mới nhiễu."
note "Các dòng [monitor] bên dưới là CPU/RAM thật của máy, in mỗi 30 giây."
if [[ "${DEMO_TUNED:-1}" == "1" ]]; then
    export OMP_NUM_THREADS=16 OMP_PROC_BIND=close OMP_PLACES=cores
    note "Cấu hình luồng: 16 luồng có ghim lõi (nhanh nhất đã đo cho một ảnh: 684,5 s)"
else
    note "Cấu hình luồng: mặc định (đã đo 761,5 s)"
fi
start_monitor "$OUT/monitor.csv"
stamp "BẮT ĐẦU suy luận"
start=$(date +%s.%N)
export FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/benchmark"
# FHE_TRACE=1: in một dòng [trace +giây] ngay khi mỗi bootstrap, ReLU, convolution, lớp hoàn thành.
# Đặt DEMO_TRACE=0 để chỉ xem dòng "Layer n took" mặc định.
if [[ "${DEMO_TRACE:-1}" == "1" ]]; then
    export FHE_TRACE=1
    note "Log chi tiết bật: mỗi dòng [trace +giây] là một bước tính (bootstrap, ReLU, convolution) vừa xong."
fi
(cd "$SERVER_DIR"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer "$KEYSET" "$OUT/input.bin" "$OUT/result.bin" 1) 2>&1 | tee "$OUT/server.log"
end=$(date +%s.%N)
stop_monitor
INFER_SECONDS="$(awk -v a="$start" -v b="$end" 'BEGIN{printf "%.1f", b-a}')"
stamp "XONG suy luận sau $INFER_SECONDS s"
echo "  File kết quả vẫn là bản mã: $(du -h "$OUT/result.bin" | cut -f1)"
pause

scene 4 "Client giải mã kết quả"
DEC="$(cd "$BACKEND/FHEClient/build"; ./FHEClient decrypt "$KEYSET" "$OUT/result.bin" 2>&1)"
echo "$DEC" | sed 's/^/  /'
PRED="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$DEC")"
echo
if [[ "$PRED" == "$TRUE_CLASS" ]]; then bold "  ĐÚNG: dự đoán $PRED, nhãn thật $TRUE_CLASS"; else bold "  SAI: dự đoán $PRED, nhãn thật $TRUE_CLASS"; fi
pause

scene 5 "Tổng kết"
echo "  Suy luận một ảnh: $INFER_SECONDS s"
awk -F, 'NR>1{ if($2>mc)mc=$2; if($3>mr)mr=$3; sc+=$2; n++ } END{ if(n) printf "  CPU trung bình %.0f%%, đỉnh %d%%; RAM đỉnh %.1f GiB\n", sc/n, mc, mr }' "$OUT/monitor.csv"
echo "  Tham chiếu đã đo trên 190 ảnh (16 ảnh cùng lúc): 174/190 = 91,58%, 105,4 s mỗi ảnh"
echo "  Toàn bộ log và benchmark: $OUT"
