#!/usr/bin/env bash
set -Eeuo pipefail

# Build OpenFHE into its own prefix so two builds can be compared. Source: v1.6.0 for this branch.
#
# Usage:
#   tools/build_openfhe.sh --profile default|optimized --source <openfhe-dir> --prefix <install-dir>
#
#   default    Same configuration as build.md.
#   optimized  Adds WITH_NATIVEOPT and WITH_TCM. The binary only runs on CPUs compatible with
#              the build machine. WITH_TCM needs autoconf, automake and libtool.
#
# Then configure FHEServer against it with -DCMAKE_PREFIX_PATH=<install-dir> and run it with
# LD_LIBRARY_PATH=<install-dir>/lib. Existing keysets stay valid because both profiles use the
# same OpenFHE version and parameters.

usage() {
    echo "Usage: $0 --profile default|optimized --source <openfhe-dir> --prefix <install-dir>" >&2
    exit 2
}

PROFILE=""
SOURCE=""
PREFIX=""
while (( $# > 0 )); do
    case "$1" in
        --profile) PROFILE="${2:-}"; shift 2 ;;
        --source) SOURCE="${2:-}"; shift 2 ;;
        --prefix) PREFIX="${2:-}"; shift 2 ;;
        *) usage ;;
    esac
done
[[ -n "$PROFILE" && -n "$SOURCE" && -n "$PREFIX" ]] || usage
[[ -f "$SOURCE/CMakeLists.txt" ]] || { echo "Not an OpenFHE source directory: $SOURCE" >&2; exit 1; }

BUILD_DIR="$SOURCE/build-$PROFILE"
OPTIONS=(-DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=$PREFIX"
         -DBUILD_UNITTESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF)
case "$PROFILE" in
    default) ;;
    optimized) OPTIONS+=(-DWITH_NATIVEOPT=ON -DWITH_TCM=ON) ;;
    *) usage ;;
esac

cmake -S "$SOURCE" -B "$BUILD_DIR" "${OPTIONS[@]}"
if [[ "$PROFILE" == "optimized" ]]; then
    # OpenFHE builds tcmalloc through its own target, which must run before the libraries.
    cmake --build "$BUILD_DIR" --target tcm --parallel "$(nproc)"
fi
cmake --build "$BUILD_DIR" --parallel "$(nproc)"
cmake --install "$BUILD_DIR"
if [[ "$PROFILE" == "optimized" ]]; then
    # OpenFHE's exported config links "-ltcmalloc", but the library is installed as
    # libtcmalloc_minimal. Without this link, building FHEServer fails with "cannot find -ltcmalloc".
    ln -sf libtcmalloc_minimal.so "$PREFIX/lib/libtcmalloc.so"
fi
echo "Installed $PROFILE OpenFHE build to $PREFIX"
