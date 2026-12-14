# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""What DefraDB calls back into: pending asynchronous queries, remote signers,
replication filters, peer keyrings and link hosts, each under a numeric handle
passed to the C API and back. DefraDB calls these functions on its own threads, which
must not wait on application code, so anything slow (completing a future,
signing) moves to an SDK thread first. Replication filters and peer keyrings
answer synchronously, so they run on DefraDB's thread and must be quick, as do
link hosts, which only queue what they are asked."""

from __future__ import annotations

import ctypes
import itertools
import threading
from concurrent.futures import Future
from typing import Callable, Dict

from . import _capi
from ._native import C, DefraResult, text
from .exceptions import DefraException, DefraSignRetryableException

SIGN_RETRYABLE = getattr(_capi, "DEFRA_SIGN_RETRYABLE", 2)
UNDELIVERABLE = "DefraDB's result could not be converted for Python"

_next = itertools.count(1)
_lock = threading.Lock()
_queries: Dict[int, Future] = {}
_signers: Dict[int, object] = {}
# By identity, not equality: a signer is one registration however it defines
# equality, and an equal but distinct instance is another.
_signer_handles: Dict[int, int] = {}
_filters: Dict[int, object] = {}


def _work(fn: Callable[[], None]) -> None:
    """Runs ``fn`` on a new SDK thread. A thread per task, like the Java SDK's
    unbounded pool: a signer may block (on a user prompt, a remote keystore),
    and a bounded pool would queue every other signature and query result
    behind it."""
    threading.Thread(target=fn, name="defra-callbacks", daemon=True).start()


def _handle() -> int:
    with _lock:
        return next(_next)


def _field_type(struct, field: str):
    """The ctypes type of a struct's function pointer field. The header spells
    these types out rather than naming its callback typedefs, and ctypes takes
    only a callback made with a field's own type."""
    for name, ctype in struct._fields_:
        if name == field:
            return ctype
    raise ImportError("defra.h's %s has no %s" % (struct.__name__, field))


# -----------------------------------------------------------------------------
# Asynchronous queries
# -----------------------------------------------------------------------------


def query(start: Callable[[int], None]) -> Future:
    """Runs an asynchronous query: ``start`` makes the native call with the
    handle its result is delivered under. The future it returns completes
    with the response, or with a :class:`DefraException`, or with whatever
    the call raised before reaching DefraDB."""
    future: Future = Future()
    handle = _handle()
    with _lock:
        _queries[handle] = future
    try:
        start(handle)
    except BaseException as error:
        with _lock:
            _queries.pop(handle, None)
        future.set_exception(error)
    return future


def _complete(future: Future, result: DefraResult) -> None:
    if result.status == 1:
        future.set_exception(DefraException(result.error))
    else:
        future.set_result(result.value)


def _on_query_result(context, res):
    # DefraDB calls this exactly once per query, so it always completes the
    # future: a result Python cannot receive is delivered as a failure.
    try:
        result = DefraResult(res.status, text(res.error), text(res.value))
    except BaseException:
        result = DefraResult(1, None, None)
    finally:
        C.defra_result_free(ctypes.byref(res))
    if result.status == 1 and result.error is None:
        result.error = UNDELIVERABLE
    with _lock:
        future = _queries.pop(context, None)
    if future is not None:
        _work(lambda: _complete(future, result))


ON_QUERY_RESULT = _capi.DefraResultCallback(_on_query_result)


# -----------------------------------------------------------------------------
# Remote signers
# -----------------------------------------------------------------------------


def signer(signer) -> int:
    """``signer``'s handle, the same for every registration of that instance:
    DefraDB fixes a DID's signer while it has live identities, and recognizes
    it by this value. A signer stays registered for the life of the process,
    since nodes keep signing through it after its identities are freed."""
    with _lock:
        handle = _signer_handles.get(id(signer))
        if handle is None:
            handle = next(_next)
            _signers[handle] = signer
            _signer_handles[id(signer)] = handle
        return handle


def _sign_with(signer, did: str, key_type: str, payload: bytes):
    if callable(getattr(signer, "sign", None)):
        return signer.sign(did, key_type, payload)
    return signer(did, key_type, payload)


def _complete_sign(completion: int, status: int, signature) -> None:
    if status != 0 or signature is None:
        C.defra_remote_sign_complete(completion, status if status != 0 else 1, None, 0)
        return
    data = bytes(signature)
    buf = (ctypes.c_uint8 * max(1, len(data))).from_buffer_copy(data.ljust(1, b"\0"))
    C.defra_remote_sign_complete(completion, 0, ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)), len(data))


def _on_sign(signer_handle, did, key_type, payload_ptr, payload_len, completion):
    # Starts the signature on an SDK thread and returns at once: no DefraDB
    # thread waits while Python signs. 0 once it has started, 1 when it could
    # not; the thread completes it with defra_remote_sign_complete.
    try:
        with _lock:
            target = _signers.get(signer_handle)
        if target is None:
            return 1
        did_s, key_type_s = text(did), text(key_type)
        payload = ctypes.string_at(payload_ptr, payload_len) if payload_len else b""

        def sign():
            signature = None
            try:
                signature = _sign_with(target, did_s, key_type_s, payload)
                status = 1 if signature is None else 0
            except DefraSignRetryableException:
                status = SIGN_RETRYABLE
            except BaseException:
                status = 1
            try:
                _complete_sign(completion, status, signature)
            except BaseException:
                _complete_sign(completion, 1, None)

        _work(sign)
        return 0
    except BaseException:
        return 1


ON_SIGN = _field_type(_capi.DefraRemoteIdentityOptions, "sign_async")(_on_sign)


# -----------------------------------------------------------------------------
# Replication filters
# -----------------------------------------------------------------------------


def filter(replication_filter) -> int:
    """A handle for ``replication_filter``, kept until :func:`release_filter`
    after its node closes."""
    handle = _handle()
    with _lock:
        _filters[handle] = replication_filter
    return handle


def release_filter(handle: int) -> None:
    with _lock:
        _filters.pop(handle, None)


def _on_replication_filter(context, collection_id, collection_name, doc_id, fields_json):
    # Whether the filter `context` names keeps a document. A filter released
    # with its node, or one that raises, refuses: a filter fails closed.
    try:
        with _lock:
            target = _filters.get(context)
        if target is None:
            return 0
        args = (text(collection_id), text(collection_name), text(doc_id), text(fields_json))
        if callable(getattr(target, "keep", None)):
            keep = target.keep(*args)
        else:
            keep = target(*args)
        return 1 if keep else 0
    except BaseException:
        return 0


ON_REPLICATION_FILTER = _field_type(_capi.DefraNodeInitOptions, "replication_filter")(_on_replication_filter)


# -----------------------------------------------------------------------------
# Peer keyrings
# -----------------------------------------------------------------------------

KEYRING_NOT_FOUND = getattr(_capi, "DEFRA_KEYRING_NOT_FOUND", 1)
# Any other nonzero status is a keystore failure, which stops the node.
KEYRING_FAILED = KEYRING_NOT_FOUND + 1
_keyrings: Dict[int, object] = {}


def keyring(peer_keyring) -> int:
    """A handle for ``peer_keyring``, kept until :func:`release_keyring`
    after its node closes."""
    handle = _handle()
    with _lock:
        _keyrings[handle] = peer_keyring
    return handle


def release_keyring(handle: int) -> None:
    with _lock:
        _keyrings.pop(handle, None)


def _keyring(context):
    with _lock:
        return _keyrings.get(context)


def _on_keyring_get(context, name, out_key, out_key_capacity, out_key_len):
    # Reads the key stored under `name`. DefraDB calls this on its network
    # thread and waits for the answer, so it runs here, not on an SDK thread.
    # An exception, or a keyring released with its node, is a failure: the
    # node does not start rather than fall back to its store.
    try:
        target = _keyring(context)
        if target is None:
            return KEYRING_FAILED
        key = target.get(text(name))
        if key is None:
            return KEYRING_NOT_FOUND
        key = bytes(key)
        out_key_len[0] = len(key)
        if len(key) <= out_key_capacity:
            ctypes.memmove(out_key, key, len(key))
        return 0
    except BaseException:
        return KEYRING_FAILED


def _on_keyring_set(context, name, key, key_len):
    # Stores `key_len` bytes under `name`, replacing any key stored there.
    try:
        target = _keyring(context)
        if target is None:
            return KEYRING_FAILED
        target.set(text(name), ctypes.string_at(key, key_len))
        return 0
    except BaseException:
        return KEYRING_FAILED


ON_KEYRING_GET = _field_type(_capi.DefraNodeInitOptions, "peer_keyring_get")(_on_keyring_get)
ON_KEYRING_SET = _field_type(_capi.DefraNodeInitOptions, "peer_keyring_set")(_on_keyring_set)


# -----------------------------------------------------------------------------
# Link hosts
# -----------------------------------------------------------------------------

_link_hosts: Dict[int, object] = {}


def link_host(host) -> int:
    """A handle for ``host``, kept until :func:`release_link_host` after its
    node closes."""
    handle = _handle()
    with _lock:
        _link_hosts[handle] = host
    return handle


def release_link_host(handle: int) -> None:
    with _lock:
        _link_hosts.pop(handle, None)


def _link_host(context):
    with _lock:
        return _link_hosts.get(context)


# These run on DefraDB's network thread, which never waits: the host promises
# to return at once. A host that raises loses that call only.


def _on_link_open(context, request, device):
    try:
        host = _link_host(context)
        if host is not None:
            host.open(request, device)
    except BaseException:
        pass  # The node's open request times out by itself.


def _on_link_send(context, link, data, length):
    # 1 when the host queued the bytes. Any failure drops them, as a full
    # queue does.
    try:
        host = _link_host(context)
        if host is None:
            return 0
        return 1 if host.send(link, ctypes.string_at(data, length) if length else b"") else 0
    except BaseException:
        return 0


def _on_link_close(context, link):
    try:
        host = _link_host(context)
        if host is not None:
            host.close(link)
    except BaseException:
        pass  # Nothing to report: the link stays until the host closes it.


def _on_link_resume(context, link):
    try:
        host = _link_host(context)
        if host is not None:
            host.resume(link)
    except BaseException:
        pass  # The node asks again the next time the link is full.


ON_LINK_OPEN = _field_type(_capi.DefraNodeInitOptions, "link_host_open")(_on_link_open)
ON_LINK_SEND = _field_type(_capi.DefraNodeInitOptions, "link_host_send")(_on_link_send)
ON_LINK_CLOSE = _field_type(_capi.DefraNodeInitOptions, "link_host_close")(_on_link_close)
ON_LINK_RESUME = _field_type(_capi.DefraNodeInitOptions, "link_host_resume")(_on_link_resume)
