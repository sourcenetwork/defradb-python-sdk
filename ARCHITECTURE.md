# Architecture

The DefraDB Python SDK embeds a DefraDB node in the host process. Calls cross one native boundary before reaching DefraDB:

```text
Python application
    │  defradb API
    ▼
Python SDK
    │  ctypes, C API (defra.h)
    ▼
libdefradb
    │
    ▼
defradb.rs
```

The Java SDK needs a JNI wrapper library between Java and the C API. Python calls the C API directly through `ctypes`, so the SDK ships no compiled code of its own: only `libdefradb` and the Python package.

## Components

- `src/defradb` contains the public API. `DefraNode` owns the native node handle and is the primary entry point; `DefraTransaction` and `DefraCollection` route the same calls through a transaction or a chosen collection. The classes, methods and their parameters mirror the Java SDK's.
- `src/defradb/_target.py` holds the methods `DefraNode` and `DefraTransaction` share. The C API takes a node's or a transaction's handle alike, so these methods are written once, on the handle each class holds.
- `src/defradb/_ops.py` has one function per C API call the SDK makes, as the Java SDK's `nativewrapper.c` has one C function per native method: each converts its arguments, fills the call's options struct, makes the call, and converts its result.
- `src/defradb/_capi.py` declares every struct, callback type and function of `defra.h` with its `ctypes` types. `tools/gen_capi.py` generates it at build time from the header that `cbindgen` writes from defradb.rs's `crates/entry-points/ffi` crate. It is not tracked.
- `src/defradb/_native.py` loads `libdefradb` and binds each function. It converts strings (UTF-8; an unpaired surrogate becomes U+FFFD, as in Java), turns each `DefraResult` into a status, error and value, and frees it with the C API's own free function.
- `libdefradb` is the `ffi` crate's library (`libffi`), built by Cargo from the companion [defradb.rs repository](https://github.com/sourcenetwork/defradb.rs), renamed when staged, and packaged in `src/defradb/_lib`.

## Calling the C API

Each call that takes options is exported as `defra_<name>_sized(..., const Options *opts, uint32_t opts_size)`; the by-value form in `defra.h` is a `static inline` wrapper, not a symbol of the library. The SDK calls the `_sized` form with a pointer to the options struct and its size. A library newer than the SDK reads only the fields the SDK passes, and the header's fields are only ever appended, so an SDK keeps working against a newer library.

A function the library does not export is left unbound: the profiling calls exist only in a library built with DefraDB's `profiling` feature, and `DefraNode.profiling_start` refuses without them, as the Java SDK does.

Key material (the store and searchable encryption keys, the P2P and Vera keys, an imported private key) is copied into buffers the call owns, which are wiped when the call returns.

## Callbacks

Some calls hand DefraDB a C callback: asynchronous queries, remote signers (`DefraRemoteSigner`), replication filters (`DefraReplicationFilter`), peer keyrings (`DefraPeerKeyring`), and link hosts (`DefraLinkHost`). DefraDB invokes them on its own threads, which `ctypes` lets run Python by taking the GIL.

- DefraDB receives numeric handles, never Python objects. `_callbacks.py` keeps the registries that map a handle back to its future, signer, filter, keyring, or link host.
- No DefraDB thread waits for Python code. Query results are delivered to a `concurrent.futures.Future` on an SDK thread. Remote signing uses defradb.rs's asynchronous signer form: the callback returns immediately, the Python signer runs on an SDK thread, and its signature is handed back with `defra_remote_sign_complete`.
- A replication filter runs on DefraDB's threads, as it must answer before the document is merged, and refuses the document if it raises.
- A link host's callbacks run on DefraDB's network thread, which never waits: the host only queues each request for its own threads. The host names each link with a handle of its own and reports what its radio does through `DefraLinkEvents`, whose calls copy their arguments and return at once.
- A registered remote signer stays referenced for the life of the process, because nodes keep signing through it after its identity handles are freed.

## Runtime lifecycle

Constructing `DefraNode` loads `libdefradb` on first use, creates an embedded native node and retains its native handle. The node also owns a background dispatcher for subscription and event callbacks. It queues events per subscription, and one thread at a time works through each queue, so a callback gets its events in order and never overlaps itself, while a slow one does not hold up other subscriptions. Calling `DefraNode.close()`, or leaving its `with` block, stops that dispatcher, detaches the link host, releases the native node, and releases its replication filter, peer keyring and link host, so applications must close every node they create.

## Source compatibility

The bindings and the library both come from a particular defradb.rs checkout. Changes to the defradb.rs C API may require corresponding SDK changes, so build and test the SDK against the defradb.rs revision that the application will use.
