# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraNode."""

from __future__ import annotations

import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Deque, Dict, Optional, Sequence, Union

from . import _callbacks, _native, _ops
from ._target import _pointer, _Target, _timeout, _value
from .exceptions import DefraException
from .identity import DefraIdentity
from .interfaces import DefraRemoteSigner
from .links import DefraLinkEvents
from .options import DefraNodeInitOptions
from .transaction import DefraTransaction

Timeout = Union[int, str]

_log = logging.getLogger("defradb")


def _identity(result) -> DefraIdentity:
    if result.status != 0:
        raise DefraException(result.error)
    return DefraIdentity(result.handle)


def _is_subscription_query(query: str) -> bool:
    """Whether ``query`` is a subscription rather than another kind of
    request (a mutation, say); leading comment lines are skipped."""
    for line in query.strip().lower().split("\n"):
        line = line.strip()
        if line.startswith("#"):
            continue
        return line.startswith("subscription")
    return False


class _Subscription:
    """A subscription's callback and the events waiting for it. One pool
    thread at a time works through the queue, so the callback sees events in
    order and never runs twice at once; other subscriptions do not wait."""

    __slots__ = ("handle", "callback", "_lock", "_events", "_draining", "_cancelled")

    def __init__(self, handle: str, callback: Callable[[str], None]):
        self.handle = handle
        self.callback = callback
        self._lock = threading.Lock()
        self._events: Deque[str] = deque()
        self._draining = False
        self._cancelled = False

    def deliver(self, value: str, executor: ThreadPoolExecutor) -> None:
        """Queues an event, and has ``executor`` work through the queue unless
        one of its threads already is."""
        with self._lock:
            if self._cancelled:
                return
            self._events.append(value)
            if self._draining:
                return
            self._draining = True
        executor.submit(self._drain)

    def cancel(self) -> None:
        """Drops the events not yet handed to the callback, and any later one."""
        with self._lock:
            self._cancelled = True
            self._events.clear()

    def _drain(self) -> None:
        while True:
            with self._lock:
                if not self._events:
                    self._draining = False
                    return
                value = self._events.popleft()
            try:
                self.callback(value)
            except BaseException:  # The next event is still delivered.
                _log.exception("a subscription callback failed")


class DefraNode(_Target):
    """An embedded DefraDB node.

    Most methods return the JSON DefraDB answers with, as a ``str``, and
    raise :class:`DefraException` when DefraDB reports an error. Each method
    that takes ``identity`` runs as that :class:`DefraIdentity`; with
    ``None``, the default, it uses the node's default authorization context.

    Close the node with :meth:`close`, or use it as a context manager.
    """

    def __init__(self, options: Optional[DefraNodeInitOptions] = None):
        """Creates and starts an embedded DefraDB node.

        :param options: node configuration; ``None`` for the defaults of
            :class:`DefraNodeInitOptions`
        """
        _native.load()
        if options is None:
            options = DefraNodeInitOptions()
        filter_handle = (
            _callbacks.filter(options.replication_filter) if options.replication_filter is not None else 0
        )
        # The keyring stays registered until the node closes: the node may
        # call it for as long as it runs.
        keyring_handle = _callbacks.keyring(options.peer_keyring) if options.peer_keyring is not None else 0
        link_host = options.link_host
        link_host_handle = _callbacks.link_host(link_host) if link_host is not None else 0
        self._replication_filter = filter_handle
        self._peer_keyring = keyring_handle
        self._link_host_handle = link_host_handle
        try:
            result = _ops.node_new(options, filter_handle, keyring_handle, link_host_handle)
        except BaseException:
            self._release_callbacks()
            raise
        if result.status != 0:
            self._release_callbacks()
            raise DefraException(result.error)
        self._target = result.handle
        self._link_host = link_host
        self._link_events = DefraLinkEvents(self, self._target) if link_host is not None else None
        self._subscriptions: Dict[str, _Subscription] = {}
        self._subscriptions_lock = threading.Lock()
        self._callback_executor = ThreadPoolExecutor(thread_name_prefix="defra-subscription")
        self._dispatcher_running = threading.Event()
        self._dispatcher_running.set()
        if link_host is not None:
            try:
                link_host.attach(self._link_events)
            except BaseException:
                self._link_events._invalidate()
                _ops.node_close(self._target)
                self._release_callbacks()
                raise
        # Polls every subscription and hands each event to its callback on an
        # SDK thread.
        self._dispatcher = threading.Thread(
            target=self._dispatch, name="defra-subscription-dispatcher", daemon=True
        )
        self._dispatcher.start()

    def _release_callbacks(self) -> None:
        _callbacks.release_filter(self._replication_filter)
        _callbacks.release_keyring(self._peer_keyring)
        _callbacks.release_link_host(self._link_host_handle)

    def _dispatch(self) -> None:
        while self._dispatcher_running.is_set():
            with self._subscriptions_lock:
                subscriptions = list(self._subscriptions.values())
            for sub in subscriptions:
                while self._dispatcher_running.is_set():
                    poll = _ops.subscription_poll(sub.handle)
                    if poll.status != 0 or not poll.value:
                        break
                    try:
                        sub.deliver(poll.value, self._callback_executor)
                    except RuntimeError:
                        return
            threading.Event().wait(0.01)

    def close(self) -> None:
        """Closes the node and releases its native resources. Subscription
        events not yet handed to their callback are dropped; a callback
        already running finishes."""
        self._dispatcher_running.clear()
        with self._subscriptions_lock:
            subscriptions = list(self._subscriptions.values())
        for sub in subscriptions:
            sub.cancel()
        self._callback_executor.shutdown(wait=False)
        # The radio stops first, so nothing it reports reaches a closed node.
        # The node closes even if the radio fails to stop.
        host, self._link_host = self._link_host, None
        try:
            if host is not None:
                host.detach()
        finally:
            if self._link_events is not None:
                self._link_events._invalidate()
            result = _ops.node_close(self._target)
            if result.status == 0:
                self._release_callbacks()
        if result.status != 0:
            raise DefraException(result.error)

    def __enter__(self) -> "DefraNode":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def get_pointer(self) -> int:
        """Returns the underlying native pointer."""
        return self._target

    def get_node_options(self) -> str:
        """Returns the node's configuration options as JSON, with sensitive
        values redacted."""
        return _value(_ops.node_options(self._target))

    def get_version(self, flag_full: bool = False, flag_json: bool = False) -> str:
        """Returns DefraDB version information.

        :param flag_full: whether to include full build information
        :param flag_json: whether to return JSON instead of plain text
        """
        return _value(_ops.version_get(flag_full, flag_json))

    # -------------------------------------------------------------------------
    # Access control
    # -------------------------------------------------------------------------

    def list_actions(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns the access-control actions available to an identity as JSON."""
        return _value(_ops.action_list(self._target, _pointer(identity)))

    def acp_purge_nac(self, identity: Optional[DefraIdentity] = None) -> str:
        """Removes every node access control relationship. DefraDB allows it
        in development mode only
        (:attr:`DefraNodeInitOptions.enable_development`), for an admin."""
        return _value(_ops.acp_nac_purge(self._target, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Collections
    # -------------------------------------------------------------------------

    def delete_collection(
        self, names: Sequence[str], active_only: bool, identity: Optional[DefraIdentity] = None
    ) -> None:
        """Deletes the selected collections.

        :param names: collection names
        :param active_only: whether only active collection versions are deleted
        """
        if isinstance(names, str):
            raise TypeError("names must be a sequence of collection names, not a str")
        _value(_ops.collection_delete(self._target, ",".join(names), 1 if active_only else 0, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Identities
    # -------------------------------------------------------------------------

    def identity_new(self, key_type: str) -> DefraIdentity:
        """Creates a new identity using the requested key type.

        :param key_type: ``"secp256k1"``, ``"secp256r1"`` or ``"ed25519"``;
            empty for the default
        :returns: the new identity handle
        """
        return _identity(_ops.identity_new(key_type))

    def identity_from_private_key(self, private_key_hex: str) -> DefraIdentity:
        """Imports an identity from a hexadecimal private key.

        :param private_key_hex: private key encoded as hexadecimal
        :returns: the imported identity handle
        """
        return _identity(_ops.identity_new_from_private_key(private_key_hex))

    def identity_from_bearer_token(self, did: str, bearer_token: str) -> DefraIdentity:
        """Creates an identity for ``did`` that authenticates with a bearer token.

        :param did: the identity's DID
        :param bearer_token: the token it presents
        """
        return _identity(_ops.identity_from_bearer_token(did, bearer_token))

    def identity_remote(
        self,
        did: str,
        key_type: str,
        public_key_hex: str,
        signer: Union[DefraRemoteSigner, Callable[[str, str, bytes], bytes]],
    ) -> DefraIdentity:
        """Registers an identity whose private key stays outside DefraDB: it
        signs through ``signer``.

        While the DID has live identities, its signer is fixed; registering it
        again with the same signer gives another handle for it. The signer
        stays referenced for the life of the process, since nodes keep signing
        through it after its identities are freed: reuse one signer instance
        rather than making one per call, or each instance stays registered.

        :param did: the identity's DID
        :param key_type: the key type, for example ``secp256r1``
        :param public_key_hex: the public key, hex-encoded
        :param signer: a :class:`DefraRemoteSigner`, or a function with the
            parameters of its ``sign``
        """
        if signer is None:
            raise DefraException("a remote identity needs a signer")
        return _identity(_ops.identity_remote(did, key_type, public_key_hex, _callbacks.signer(signer)))

    def identity_did(self, identity: DefraIdentity) -> str:
        """Returns an identity's DID (``did:key:...``), the name ACP calls take
        for an actor."""
        return _value(_ops.identity_did(_pointer(identity)))

    def export_identity_private_key(self, identity: DefraIdentity) -> str:
        """Exports an identity private key as a hexadecimal string."""
        return _value(_ops.identity_export_private_key(identity.get_pointer()))

    def free_identity(self, identity: DefraIdentity) -> None:
        """Releases a native identity handle."""
        _ops.identity_free(identity.get_pointer())

    def set_node_identity(self, identity: Optional[DefraIdentity]) -> str:
        """Sets the identity that signs the node's blocks; ``None`` clears it."""
        return _value(_ops.node_set_identity(self._target, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Transactions
    # -------------------------------------------------------------------------

    def transaction_create(self, is_read_only: bool) -> DefraTransaction:
        """Creates a database transaction.

        :param is_read_only: whether the transaction is read-only
        :returns: the new transaction
        """
        result = _ops.transaction_create(self._target, is_read_only)
        if result.status != 0:
            raise DefraException(result.error)
        return DefraTransaction(result.handle)

    # -------------------------------------------------------------------------
    # Peer-to-peer
    # -------------------------------------------------------------------------

    def add_p2p_collection(self, collections: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds collections to the P2P collection set.

        :param collections: collection selectors encoded as JSON
        """
        return _value(_ops.p2p_collection_add(self._target, collections, _pointer(identity)))

    def delete_p2p_collection(self, collections: str, identity: Optional[DefraIdentity] = None) -> str:
        """Removes collections from the P2P collection set.

        :param collections: collection selectors encoded as JSON
        """
        return _value(_ops.p2p_collection_delete(self._target, collections, _pointer(identity)))

    def list_p2p_collections(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns the P2P collection set as JSON."""
        return _value(_ops.p2p_collection_list(self._target, _pointer(identity)))

    def add_p2p_document(self, collections: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds documents to the P2P document set."""
        return _value(_ops.p2p_document_add(self._target, collections, _pointer(identity)))

    def delete_p2p_document(self, collections: str, identity: Optional[DefraIdentity] = None) -> str:
        """Removes documents from the P2P document set."""
        return _value(_ops.p2p_document_delete(self._target, collections, _pointer(identity)))

    def list_p2p_documents(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns the P2P document set as JSON."""
        return _value(_ops.p2p_document_list(self._target, _pointer(identity)))

    def connect_p2p_peers(self, peer_addresses: str, identity: Optional[DefraIdentity] = None) -> str:
        """Connects to P2P peer addresses.

        :param peer_addresses: peer multiaddresses encoded as JSON
        """
        return _value(_ops.p2p_connect(self._target, peer_addresses, _pointer(identity)))

    def disconnect_p2p_peers(self, peer_addresses: str, identity: Optional[DefraIdentity] = None) -> str:
        """Disconnects from P2P peer addresses.

        :param peer_addresses: peer multiaddresses encoded as JSON
        """
        return _value(_ops.p2p_disconnect(self._target, peer_addresses, _pointer(identity)))

    def get_p2p_info(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns information about the P2P node as JSON."""
        return _value(_ops.p2p_info(self._target, _pointer(identity)))

    def list_p2p_active_peers(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns active P2P peers as JSON."""
        return _value(_ops.p2p_peer_list(self._target, _pointer(identity)))

    def add_p2p_replicator(
        self,
        collections: str,
        addresses: str,
        filters_json: Optional[str] = None,
        identity: Optional[DefraIdentity] = None,
    ) -> str:
        """Adds a P2P replicator for collections and peer addresses.

        :param collections: comma-separated collection names
        :param addresses: peer addresses encoded as JSON
        :param filters_json: a JSON object keyed by collection name, each
            value a replication filter, so the replicator receives only the
            documents its filters match; None, empty or ``{}`` filters
            nothing. A :class:`DefraIdentity` here is taken as ``identity``,
            as Java's ``addP2PReplicator(collections, addresses, identity)``.
        """
        if isinstance(filters_json, DefraIdentity) and identity is None:
            filters_json, identity = None, filters_json
        return _value(_ops.p2p_replicator_add(self._target, collections, addresses, filters_json, _pointer(identity)))

    def delete_p2p_replicator(self, collections: str, id: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes a P2P replicator.

        :param collections: comma-separated collections to stop replicating,
            or an empty string for every one
        :param id: replicator identifier
        """
        return _value(_ops.p2p_replicator_delete(self._target, collections, id, _pointer(identity)))

    def list_p2p_replicators(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns configured P2P replicators as JSON."""
        return _value(_ops.p2p_replicator_list(self._target, _pointer(identity)))

    def retry_p2p_replicators(self, identity: Optional[DefraIdentity] = None) -> str:
        """Retries every replicator that failed to receive updates."""
        return _value(_ops.p2p_replicator_retry(self._target, _pointer(identity)))

    def sync_p2p_branchable_collection(
        self, collection_id: str, timeout_millis: Timeout, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Synchronizes a branchable collection from connected P2P peers.

        :param collection_id: collection identifier
        :param timeout_millis: how long the sync may take, in milliseconds;
            zero for no limit. A Go duration string such as ``"30s"`` is still
            taken, but deprecated.
        """
        return _value(
            _ops.p2p_sync_branchable(self._target, collection_id, _timeout(timeout_millis), _pointer(identity))
        )

    def sync_p2p_collection_versions(
        self, version_ids: str, timeout_millis: Timeout, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Synchronizes collection versions from connected P2P peers.

        :param version_ids: collection version identifiers, comma-separated
        :param timeout_millis: how long the sync may take, in milliseconds;
            zero for no limit. A Go duration string such as ``"30s"`` is still
            taken, but deprecated.
        """
        return _value(_ops.p2p_sync_versions(self._target, version_ids, _timeout(timeout_millis), _pointer(identity)))

    def sync_p2p_documents(
        self, collection: str, doc_ids: str, timeout_millis: Timeout, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Synchronizes documents from connected P2P peers.

        :param collection: collection name
        :param doc_ids: document identifiers, comma-separated
        :param timeout_millis: how long the sync may take, in milliseconds;
            zero for no limit. A Go duration string such as ``"30s"`` is still
            taken, but deprecated.
        """
        return _value(
            _ops.p2p_document_sync(self._target, collection, doc_ids, _timeout(timeout_millis), _pointer(identity))
        )

    # -------------------------------------------------------------------------
    # Mobile
    # -------------------------------------------------------------------------

    def get_shareable_address(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns an address another device can connect to this node at."""
        return _value(_ops.mobile_shareable_address(self._target, _pointer(identity)))

    def get_sync_status(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns how far this node's sync has got."""
        return _value(_ops.mobile_sync_status(self._target, _pointer(identity)))

    def notify_network_change(self, identity: Optional[DefraIdentity] = None) -> str:
        """Tells the node its network changed, so it reconnects."""
        return _value(_ops.mobile_notify_network_change(self._target, _pointer(identity)))

    def get_peer_details(self, peer_id: str, identity: Optional[DefraIdentity] = None) -> str:
        """Returns what this node knows of a peer.

        :param peer_id: the peer's ID
        """
        return _value(_ops.mobile_peer_details(self._target, peer_id, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Subscriptions and events
    # -------------------------------------------------------------------------

    def subscribe(self, query: str, callback: Callable[[str], None]) -> str:
        """Subscribes to a GraphQL query and dispatches each result to a callback.

        The callback gets results in order, one at a time: it must not wait
        for a later result of the same subscription. An exception it raises is
        logged to the ``defradb`` logger, and the next result still follows.

        :param query: a GraphQL subscription
        :param callback: called with each subscription result, on an SDK thread
        :returns: the subscription identifier, for :meth:`unsubscribe`
        """
        if not _is_subscription_query(query):
            raise DefraException("Query is not a subscription. Use execute_query for mutations and regular queries.")
        result = _ops.query_execute(self._target, query, 0, "", "")
        if result.status == 1:
            raise DefraException(result.error)
        if result.status != 2:
            raise DefraException("Expected subscription response (status 2), got status: %d" % result.status)
        with self._subscriptions_lock:
            self._subscriptions[result.value] = _Subscription(result.value, callback)
        return result.value

    def subscribe_events(
        self, names: str, callback: Callable[[str], None], identity: Optional[DefraIdentity] = None
    ) -> str:
        """Subscribes to node events, delivering each to ``callback`` on an SDK
        thread, in order and one at a time, as for :meth:`subscribe`. End it
        with :meth:`unsubscribe`.

        :param names: comma-separated event names
        :param callback: receives each event as JSON
        :returns: the subscription's ID
        """
        result = _ops.event_subscribe(self._target, names, _pointer(identity))
        # A subscription answers with status 2 and its ID.
        if result.status != 0 and result.status != 2:
            raise DefraException(result.error)
        with self._subscriptions_lock:
            self._subscriptions[result.value] = _Subscription(result.value, callback)
        return result.value

    def unsubscribe(self, id: str) -> None:
        """Cancels a query or event subscription. Events not yet handed to its
        callback are dropped; a callback already running finishes.

        :param id: the subscription identifier
        """
        with self._subscriptions_lock:
            sub = self._subscriptions.pop(id, None)
        if sub is not None:
            sub.cancel()
            _value(_ops.subscription_close(id))

    # -------------------------------------------------------------------------
    # Profiling
    # -------------------------------------------------------------------------

    @staticmethod
    def profiling_start(output_path: str) -> str:
        """Starts recording a trace of DefraDB's work to ``output_path``.

        Only a library built with DefraDB's ``profiling`` feature records; any
        other refuses.

        :param output_path: the trace file to write
        """
        _native.load()
        return _value(_ops.profiling_start(output_path))

    @staticmethod
    def profiling_stop() -> str:
        """Stops the trace :meth:`profiling_start` started and writes it."""
        _native.load()
        return _value(_ops.profiling_stop())
