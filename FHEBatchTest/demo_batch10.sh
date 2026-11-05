#!/usr/bin/env bash
set -Eeuo pipefail
# Demo kịch bản 2: 10 ảnh trong một batch, cả 10 ảnh được xử lý song song trên bản mã.
# Cách dùng:  ./demo_batch10.sh
# Biến tùy chọn: DEMO_PAUSE=1 (chờ Enter giữa các cảnh), DEMO_DELAY=<giây>, FHE_SERVER_BUILD.
# Thời gian chạy khoảng 26 phút (số đo: 1505-1535 s suy luận cho một batch, cộng mã hóa và giải mã).
# 10 ảnh cố định: 5 Handgun + 5 Knife, đều được dự đoán đúng trong lần chạy 190 ảnh trước.

source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/demo_common.sh"

IMAGES=(Handgun/2001_0.png Handgun/2003_0.png Handgun/2004_0.png Handgun/2005_0.png Handgun/2006_0.png
        Knife/4079_0.png Knife/4080_0.png Knife/4081_0.png Knife/4082_0.png Knife/4083_0.png)
OUT="$SCRIPT_DIR/results/demo_batch10_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT/inputs" "$OUT/results"

clear || true
bold "DEMO: 10 ảnh trong một batch, xử lý song song trên dữ liệu mã hóa (CKKS, OpenFHE 1.0.4, ResNet-20)"
check_environment
echo "  Máy: $(lscpu | awk -F: '/Model name/ {gsub(/^ +/,"",$2); print $2}'), $(nproc) luồng, $(awk '/MemTotal:/ {printf "%.0f", $2/1048576}' /proc/meminfo) GiB RAM"
pause

scene 1 "Danh sách 10 ảnh"
for rel in "${IMAGES[@]}"; do [[ -f "$DATASET/$rel" ]] || die "không thấy ảnh $rel"; echo "  $rel"; done
pause

scene 2 "Client mã hóa 10 ảnh"
show_security_split
i=0
for rel in "${IMAGES[@]}"; do
    i=$((i+1)); printf -v nm '%02d' "$i"
    start=$(date +%s.%N)
    (cd "$BACKEND/FHEClient/build"; ./FHEClient encrypt "$KEYSET" "$DATASET/$rel" "$OUT/inputs/$nm.bin") >/dev/null 2>&1
    end=$(date +%s.%N)
    printf '  [%s/10] %s mã hóa trong %.2f s (%s)\n' "$i" "$rel" "$(awk -v a="$start" -v b="$end" 'BEGIN{print b-a}')" "$(du -h "$OUT/inputs/$nm.bin" | cut -f1)"
done
: > "$OUT/manifest.tsv"
for ((k=1;k<=10;k++)); do printf -v nm '%02d' "$k"; printf '%s\t%s\n' "$OUT/inputs/$nm.bin" "$OUT/results/$nm.bin" >> "$OUT/manifest.tsv"; done
pause

scene 3 "Server xử lý 10 ảnh cùng lúc trên bản mã"
note "Khóa được nạp một lần cho mỗi giai đoạn, rồi cả 10 ảnh chạy song song (mỗi ảnh 3 luồng OpenMP)."
note "Dòng [stage ...] cho biết thời gian thực của cả batch ở từng giai đoạn."
note "Các dòng [monitor] là CPU/RAM thật của máy, in mỗi 30 giây."
export FHE_IMAGE_PARALLEL=10 FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/benchmark"
unset FHE_INNER_THREADS
start_monitor "$OUT/monitor.csv"
stamp "BẮT ĐẦU suy luận batch"
start=$(date +%s.%N)
(cd "$SERVER_DIR"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" "$OUT/manifest.tsv" "$OUT/checkpoints" "$OUT/metrics.tsv" 1) 2>&1 | tee "$OUT/server.log"
end=$(date +%s.%N)
stop_monitor
BATCH_SECONDS="$(awk -v a="$start" -v b="$end" 'BEGIN{printf "%.1f", b-a}')"
stamp "XONG suy luận batch sau $BATCH_SECONDS s ($(awk -v s="$BATCH_SECONDS" 'BEGIN{printf "%.1f", s/10}') s mỗi ảnh)"
pause

scene 4 "Client giải mã 10 kết quả"
correct=0
printf '  %-24s %-9s %-9s %10s %10s  %s\n' "ảnh" "nhãn" "dự đoán" "handgun" "knife" "kết quả"
i=0
for rel in "${IMAGES[@]}"; do
    i=$((i+1)); printf -v nm '%02d' "$i"
    truth="$(basename -- "$(dirname -- "$rel")")"
    dec="$(cd "$BACKEND/FHEClient/build"; ./FHEClient decrypt "$KEYSET" "$OUT/results/$nm.bin" 2>&1 || true)"
    pred="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$dec")"
    hl="$(awk -F': ' '/^Handgun:/ {print $2; exit}' <<< "$dec")"
    kl="$(awk -F': ' '/^Knife:/ {print $2; exit}' <<< "$dec")"
    if [[ "$pred" == "$truth" ]]; then verdict="ĐÚNG"; correct=$((correct+1)); else verdict="SAI"; fi
    printf '  %-24s %-9s %-9s %10s %10s  %s\n' "$rel" "$truth" "${pred:-?}" "${hl:-?}" "${kl:-?}" "$verdict"
done
echo; bold "  Đúng $correct/10"
pause

scene 5 "Tổng kết"
echo "  Suy luận cả batch: $BATCH_SECONDS s, trung bình $(awk -v s="$BATCH_SECONDS" 'BEGIN{printf "%.1f", s/10}') s mỗi ảnh"
echo "  Tham chiếu: chạy tuần tự từng ảnh khoảng 456 s mỗi ảnh (đã đo trên 4 ảnh)"
awk -F, 'NR>1{ if($2>mc)mc=$2; if($3>mr)mr=$3; if($4>ms)ms=$4; sc+=$2; n++ } END{ if(n) printf "  CPU trung bình %.0f%%, đỉnh %d%%; RAM đỉnh %.1f GiB; swap đỉnh %d MiB\n", sc/n, mc, mr, ms }' "$OUT/monitor.csv"
echo "  Tham chiếu đã đo trên 190 ảnh: 174/190 = 91,58%, 105,4 s mỗi ảnh (16 ảnh cùng lúc)"
echo "  Toàn bộ log và benchmark: $OUT"
