#!/bin/bash
# Builds the SDK against a defradb.rs checkout: the Rust C API library
# (crates/entry-points/ffi) with cargo, its header defra.h with cbindgen, the
# ctypes bindings generated from that header, and the wheel that packages them.
set -euo pipefail

linux_present=false
macos_present=false
cleanup=false
defra_dir=""
features=""
python="${PYTHON:-python3}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
    echo "Usage: ./build.sh --defra-dir <defradb.rs> [ --linux ] [ --macos ] [ --cleanup ] [ --features <list> ]"
    echo "Select --linux or --macos, matching the host."
    echo "--features replaces the ffi crate's default features."
    echo "PYTHON names the interpreter that generates the bindings and builds the wheel (default: python3)."
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --linux) linux_present=true; shift ;;
        --macos) macos_present=true; shift ;;
        --cleanup) cleanup=true; shift ;;
        --defra-dir|--features)
            if [[ $# -lt 2 || -z "$2" || "$2" = --* ]]; then
                echo "Error: $1 requires a value"
                exit 1
            fi
            case "$1" in
                --defra-dir) defra_dir="$2" ;;
                --features) features="$2" ;;
            esac
            shift 2
            ;;
        --help|-h) usage; exit 0 ;;
        *) echo "Unknown argument: $1"; usage; exit 1 ;;
    esac
done

if [ -z "$defra_dir" ]; then
    echo "Error: --defra-dir is required"
    usage
    exit 1
fi
if [ "$linux_present" = false ] && [ "$macos_present" = false ]; then
    echo "Error: select --linux or --macos"
    exit 1
fi
if [ "$linux_present" = true ] && [ "$(uname -s)" != Linux ]; then
    echo "Error: --linux requires a Linux host"
    exit 1
fi
if [ "$macos_present" = true ] && [ "$(uname -s)" != Darwin ]; then
    echo "Error: --macos requires a macOS host"
    exit 1
fi

if [ ! -d "$defra_dir" ]; then
    echo "Error: --defra-dir $defra_dir is not a directory (relative paths start from $(pwd))"
    exit 1
fi
defra_dir_abs="$(cd "$defra_dir" && pwd)"
if [ ! -f "$defra_dir_abs/crates/entry-points/ffi/cbindgen.toml" ]; then
    echo "Error: $defra_dir_abs is not a defradb.rs checkout (no crates/entry-points/ffi/cbindgen.toml)"
    exit 1
fi
target_dir="${CARGO_TARGET_DIR:-$defra_dir_abs/target}"

for tool in cargo cbindgen "$python"; do
    if ! command -v "$tool" >/dev/null; then
        echo "Error: $tool not found on PATH"
        exit 1
    fi
done
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    echo "Error: $python is older than Python 3.9"
    exit 1
fi
if ! "$python" -m pip --version >/dev/null 2>&1; then
    echo "Error: $python has no pip, which builds the wheel (on Debian and Ubuntu: apt install python3-pip)"
    exit 1
fi

package_dir="$script_dir/src/defradb"
header="$script_dir/build/defra.h"
mkdir -p "$script_dir/build" "$package_dir/_lib"

echo "Generating defra.h..."
cbindgen --quiet \
    --config "$defra_dir_abs/crates/entry-points/ffi/cbindgen.toml" \
    --crate ffi \
    --output "$header" \
    "$defra_dir_abs"

echo "Generating the ctypes bindings..."
"$python" "$script_dir/tools/gen_capi.py" "$header" "$package_dir/_capi.py"

# The ffi crate builds libffi; the SDK ships it as libdefradb. Only the cdylib
# is built, and on Linux it is linked with that name as its DT_SONAME. The
# flag reaches the ffi crate alone, so no dependency rebuilds for it.
feature_args=()
if [ -n "$features" ]; then
    feature_args=(--no-default-features --features "$features")
fi
link_args=()
if [ "$(uname -s)" = Linux ]; then
    link_args=(-C link-arg=-Wl,-soname,libdefradb.so)
fi

echo "Building libdefradb..."
(cd "$defra_dir_abs" && cargo rustc --release -p ffi --lib --crate-type cdylib ${feature_args[@]+"${feature_args[@]}"} -- ${link_args[@]+"${link_args[@]}"})
rm -f "$package_dir/_lib/"libdefradb.*
if [ "$(uname -s)" = Darwin ]; then
    cp "$target_dir/release/libffi.dylib" "$package_dir/_lib/libdefradb.dylib"
else
    cp "$target_dir/release/libffi.so" "$package_dir/_lib/libdefradb.so"
fi

echo "Packaging the wheel..."
rm -rf "$script_dir/dist" "$script_dir/build/lib"* "$script_dir/build/bdist."*
"$python" -m pip wheel --no-deps --wheel-dir "$script_dir/dist" "$script_dir"
# setuptools' staging folders, left behind empty or stale.
rm -rf "$script_dir/build/lib"* "$script_dir/build/bdist."* "$script_dir/src/"*.egg-info
ls "$script_dir/dist"/*.whl

if [ "$cleanup" = true ]; then
    echo "Cleaning up build artifacts..."
    rm -f "$header" "$package_dir/_capi.py"
    rm -rf "$package_dir/_lib"
fi
