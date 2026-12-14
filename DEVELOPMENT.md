# Development

This guide covers building, testing, and troubleshooting the DefraDB Python SDK. For an overview of how its pieces fit together, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Prerequisites

Building requires macOS or Linux, Python 3.9 or newer with `pip`, and a checkout of [defradb.rs](https://github.com/sourcenetwork/defradb.rs).

Every build needs [rustup](https://rustup.rs), which installs the Rust toolchain pinned in the checkout's `rust-toolchain.toml` the first time Cargo runs there, and `cbindgen` (`cargo install cbindgen`). defradb.rs also needs `protoc` (`brew install protobuf`, or `protobuf-compiler` on Debian and Ubuntu); on Linux it also needs `libssl-dev`, `pkg-config` and `libdbus-1-dev`. On Debian and Ubuntu, `pip` comes from `python3-pip`.

## Automated build

```shell
# Linux
./build.sh --defra-dir /path/to/defradb.rs --linux

# macOS
./build.sh --defra-dir /path/to/defradb.rs --macos
```

The script:

1. Generates `build/defra.h` from the checkout's `crates/entry-points/ffi` crate with `cbindgen`, using that crate's `cbindgen.toml`.
2. Generates `src/defradb/_capi.py` from that header with `tools/gen_capi.py`: every struct, callback type and function, with its `ctypes` types.
3. Builds the crate's shared library with `cargo rustc --release -p ffi --lib --crate-type cdylib`. Cargo names the library `libffi`; the script stages it as `src/defradb/_lib/libdefradb.so` (or `.dylib`), and on Linux links it with that name as its `DT_SONAME`. `CARGO_TARGET_DIR` is respected.
4. Builds the wheel into `dist/` with `pip wheel`. The wheel is tagged for the host's platform and any Python 3, since it carries a native library but no Python extension.

Options:

- `--features <list>` replaces the `ffi` crate's default features, for example `--features native,wasmtime-runtime,p2p,profiling` to add profiling to the defaults (`native`, `wasmtime-runtime` and `p2p`, which runs P2P over pinc).
- `--cleanup` removes the generated header, bindings and native library after packaging.
- `PYTHON=<interpreter>` selects the Python that generates the bindings and builds the wheel (default `python3`).
- `--help` displays usage.

After a build, the source tree is usable as is: `PYTHONPATH=src python3 ...` imports the SDK with the library it just built, without installing the wheel.

## Tests

CI builds the library on macOS and Linux and runs the tests:

```shell
export PYTHONPATH=src

# Smoke test: creates and closes an in-memory node
python3 test/defra_test.py

# Links test: connects two nodes over an in-memory radio
python3 test/defra_links_test.py

# API test: exercises every SDK call on in-memory nodes
DEFRA_ALLOW_NON_GO_VERIFIABLE_SIGNING=1 python3 test/defra_api_test.py
```

`defra_api_test.py` is a port of the Java SDK's `DefraApiTest`: it calls every public method, checks the results of the core flows, prints each failure, and ends with a pass and fail count. Its remote-signer check signs with a P-256 key, which defradb.rs refuses unless `DEFRA_ALLOW_NON_GO_VERIFIABLE_SIGNING=1` is set, since Go peers cannot verify ES256 blocks.

## Troubleshooting

### `the DefraDB native library is missing`

The package has no `_lib/libdefradb.so` (or `.dylib`). Run `build.sh`, or install a wheel built for this platform.

### `No module named 'defradb._capi'`

The bindings have not been generated. Run `build.sh`, which writes them from the checkout's header.

### `has no pip`

`build.sh` builds the wheel with `pip`. On Debian and Ubuntu, install `python3-pip`.

### A call fails with `AttributeError` on an options struct

The bindings and the library come from different defradb.rs revisions, or the SDK uses a field the checkout's C API does not have. Rebuild with `build.sh` against the checkout the SDK targets.
