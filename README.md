# DefraDB Python SDK

Embed [DefraDB](https://github.com/sourcenetwork/defradb.rs) in Python applications on macOS and Linux. The SDK exposes DefraDB's collections, documents, queries, transactions, identities, access control, peer-to-peer networking, and other node APIs through a Python interface over the C API of defradb.rs, the Rust implementation of DefraDB.

The SDK mirrors the [DefraDB Java SDK](https://github.com/sourcenetwork/defradb-java-sdk): the same classes (`DefraNode`, `DefraTransaction`, `DefraCollection`, `DefraNodeInitOptions` and the rest), with the same methods named in snake_case. Java's `node.addDocument(json, false, "", options)` is `node.add_document(json, False, "", options)`.

Read the DefraDB documentation at [docs.source.network](https://docs.source.network/defradb).

> [!WARNING]
> This SDK is experimental and under active development. It aims to track DefraDB's client APIs, but is not yet recommended for production use. Thoroughly test your integration and keep the SDK and DefraDB source revisions aligned.

## Contents

- [Build](#build)
- [Install](#install)
- [Start a node](#start-a-node)
- [Sync over your own radio](#sync-over-your-own-radio)
- [From the Java SDK](#from-the-java-sdk)
- [Documentation](#documentation)
- [Community](#community)

## Build

The SDK targets the latest defradb.rs default branch and builds from source together with a local checkout of it. Published packages are not yet available.

### Requirements

- macOS or Linux
- Git
- Python 3.9 or newer, with `pip`
- [rustup](https://rustup.rs), which installs the Rust toolchain defradb.rs pins
- `cbindgen` (`cargo install cbindgen`), which generates the C header
- The system packages defradb.rs builds with: `protoc` on both hosts, plus OpenSSL, `pkg-config` and D-Bus development headers on Linux

Clone both repositories, then build for the host:

```shell
git clone https://github.com/sourcenetwork/defradb.rs.git
git clone https://github.com/sourcenetwork/defradb-python-sdk.git
cd defradb-python-sdk

# Linux
./build.sh --defra-dir ../defradb.rs --linux

# macOS
./build.sh --defra-dir ../defradb.rs --macos
```

The build writes a wheel to `dist/`, for the host's platform and architecture and any Python 3.9 or newer. Add `--cleanup` to remove the generated header, bindings and native library from the source tree after packaging. `--features` chooses the Cargo features of the native library; see [DEVELOPMENT.md](DEVELOPMENT.md).

## Install

Install the wheel into a virtual environment:

```shell
python3 -m venv .venv
source .venv/bin/activate
pip install dist/defradb-*.whl
```

Distributions that follow PEP 668, such as Ubuntu 23.04 and later and Debian 12, refuse `pip install` into the system Python with `externally-managed-environment`; a virtual environment avoids that. On Debian and Ubuntu, `python3 -m venv` needs the `python3-venv` package.

The wheel bundles the native library for the platform it was built on. It must be built for the same operating system and architecture on which it runs. On Linux, the native library links against the system's OpenSSL 3 (`libssl.so.3` and `libcrypto.so.3`), which must be installed where the application runs.

## Start a node

The following creates an in-memory node. The embedded node never starts an HTTP API server, and `DefraNodeInitOptions` turns peer-to-peer networking off by default; set `disable_p2p` to `False` to start it:

```python
from defradb import DefraCollectionOptions, DefraException, DefraNode, DefraNodeInitOptions

options = DefraNodeInitOptions()
options.in_memory = True

try:
    with DefraNode(options) as node:
        node.add_collection("type User { name: String age: Int }")

        users = DefraCollectionOptions()
        users.name = "User"
        node.add_document('{"name": "Ada", "age": 36}', False, "", users)

        print(node.execute_query("{ User { name age } }"))
except DefraException as error:
    print(error)
```

Peer-to-peer networking runs over pinc. A node binds one UDP `ip:port` (`listening_addresses = "127.0.0.1:0"` picks a free loopback port; empty does the same), and `get_p2p_info()` lists the addresses other nodes reach it at, as `<peer id>@<ip>:<port>`. Those are the addresses `connect_p2p_peers`, `add_p2p_replicator` and the `peers` option take. Topic broadcasts reach other nodes through the hubs named in `pinc_hubs`. To keep the node's peer key in a platform keystore rather than its store, set `peer_keyring` to a `DefraPeerKeyring`.

`DefraNode` is the main SDK entry point. Its methods return the JSON strings DefraDB answers with, and raise `DefraException` when a native operation fails. Close a node with `close()`, or use it as a context manager as above.

## Sync over your own radio

Nearby nodes can reach each other with no network at all, over local links: byte channels a radio opens, such as Bluetooth LE L2CAP channels. The SDK ships no radio. Implement `DefraLinkHost` over yours and set it on the node's options; it starts and stops with the node:

```python
options = DefraNodeInitOptions()
options.disable_p2p = False
options.link_host = MyRadio()  # a DefraLinkHost
node = DefraNode(options)
```

The node decides which devices get a link, proves who is on the other end, and runs its P2P connection over the link like any other path. The host finds devices, opens and accepts channels, and moves bytes:

- The node gives the host a `DefraLinkEvents` in `attach`, where it reports the devices it discovers and loses, and the bytes its links receive.
- The host names each link with a handle of its own, never reused. It reports a link it opened for the node with `opened` and one the other device opened with `accepted`, once the channel can take bytes; when either returns `False`, it closes the channel.
- `open`, `send`, `close` and `resume` run on DefraDB's network thread: they only queue work for the host's own threads, and must not call DefraDB. `send` returns whether the bytes were queued.

`max_links` caps the links open at once, and `get_peer_details` names a peer reached over a link with `"path":"link"`. [test/defra_links_test.py](test/defra_links_test.py) joins two nodes over an in-memory radio.

## From the Java SDK

Every Java class has a Python class of the same name, except the Android-only ones (`DefraProximity`, `DefraNetworkWatch`), and every Java method a Python method with the same parameters in the same order:

| Java | Python |
| --- | --- |
| `node.addDocument(json, false, "", options)` | `node.add_document(json, False, "", options)` |
| `node.addDocument(json, false, "", options, identity)` | `node.add_document(json, False, "", options, identity)` |
| `node.ACPGetNACStatus()` | `node.acp_get_nac_status()` |
| `options.inMemory = true` | `options.in_memory = True` |
| `collection.VersionID()` | `collection.version_id()` |
| `CompletableFuture<String> executeQueryAsync(...)` | `concurrent.futures.Future` from `execute_query_async(...)` |
| `String[] docIDs` | a list of strings |
| `events.received(link, buffer, offset, length)` | `events.received(link, memoryview(buffer)[offset:offset + length])` |
| a lambda for `DefraRemoteSigner` or `DefraReplicationFilter` | a subclass, or a plain function with the same parameters |

Java's overloads become optional arguments: the overload without an identity is the same method with `identity` left out, which defaults to `None`. The sync methods take their timeout in milliseconds as an `int`; a Go duration string such as `"30s"` still works, with a `DeprecationWarning`, as Java's deprecated `String` overloads do.

## Documentation

- [Architecture](ARCHITECTURE.md): how Python, ctypes, and the defradb.rs C API fit together
- [Development](DEVELOPMENT.md): build internals, tests, and troubleshooting
- [DefraDB documentation](https://docs.source.network/defradb): database concepts and DQL
- [Python API sources](src/defradb): the docstrings are the SDK API reference

## Community

Ask questions and share feedback in [Discord](https://source.network/discord) or [GitHub Discussions](https://github.com/sourcenetwork/defradb/discussions). Please report SDK-specific bugs in this repository's [issue tracker](https://github.com/sourcenetwork/defradb-python-sdk/issues).

DefraDB and this SDK are part of the [Source](https://source.network) ecosystem.

