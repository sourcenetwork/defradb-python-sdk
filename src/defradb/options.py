# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraNodeInitOptions and DefraCollectionOptions."""

from __future__ import annotations

from typing import Optional


class DefraCollectionOptions:
    """Selects a collection, and its block signing, for a collection operation.

    Attributes:
        version: The collection version identifier, or an empty string if
            unspecified.
        collection_id: The collection identifier, or an empty string if
            unspecified.
        name: The collection name, or an empty string if unspecified.
        get_inactive: Whether inactive collection versions may be selected.
        enable_signing: Whether the operation signs its blocks: ``None`` uses
            the node-level default; ``True`` or ``False`` explicitly enables
            or disables signing.
    """

    def __init__(self) -> None:
        self.version: str = ""
        self.collection_id: str = ""
        self.name: str = ""
        self.get_inactive: bool = False
        self.enable_signing: Optional[bool] = None


class DefraNodeInitOptions:
    """Configures the node :class:`DefraNode` creates.

    The defaults match the Java SDK's: an on-disk store, and P2P networking
    off (set ``disable_p2p`` to ``False`` to start it).

    Attributes:
        db_path: Filesystem path for the database store.
        listening_addresses: Comma-separated P2P listen addresses.
        replicator_retry_intervals: Comma-separated replicator retry
            intervals, in seconds.
        peers: Comma-separated bootstrap peer addresses.
        identity: Identity used by the node, or ``None`` if unspecified.
        in_memory: Whether the database store runs in memory.
        disable_p2p: Whether P2P networking is disabled.
        disable_api: Has no effect: the embedded node does not serve the HTTP
            API. Deprecated.
        enable_node_acp: Whether node access control is enabled.
        max_transaction_retries: Maximum number of retries per transaction;
            zero uses the DefraDB default.
        store_type: Store implementation name, such as ``badger`` or
            ``memory``.
        badger_file_size: Maximum store value-log file size in bytes.
        badger_encryption_key: Store encryption key, or ``None`` if
            encryption is disabled.
        enable_signing: Has no effect: blocks are signed by default.
            Deprecated: use ``disable_signing`` to turn block signing off.
        searchable_encryption_key: Key used for searchable encryption, or
            ``None`` if disabled.
        p2p_block_sync_timeout_ms: Timeout in milliseconds for synchronizing
            block links over P2P.
        lens_pool_size: Number of lens runtime instances in the pool.
        chunk_size: Blockstore chunk size; zero uses the DefraDB default.
        enable_pub_sub: Whether the P2P PubSub system is enabled.
        enable_relay: Whether the P2P relay system is enabled.
        enable_clear_backoff_on_retry: Whether connection backoff is cleared
            before retrying.
        p2p_private_key: Private key for the P2P node, or ``None`` to
            generate one.
        http_address: Address on which the HTTP API listens.
        http_allowed_origins: Comma-separated origins allowed by HTTP CORS
            handling.
        tls_cert_path: Path to the HTTP TLS certificate.
        tls_key_path: Path to the HTTP TLS private key.
        http_read_timeout_ms: HTTP connection read timeout in milliseconds.
        http_write_timeout_ms: HTTP connection write timeout in milliseconds.
        http_idle_timeout_ms: HTTP connection idle timeout in milliseconds.
        document_acp_type: Document ACP implementation: ``none``, ``local``
            or ``remote``.
        document_acp_path: Filesystem path for the document ACP system.
        remote_dac_log_id: Log identifier used by remote document ACP.
        remote_dac_grpc_address: gRPC address used by remote document ACP.
        remote_dac_comet_rpc_address: Comet RPC address used by remote
            document ACP.
        node_acp_path: Filesystem path for the node ACP system.
        disable_signing: Run without signing blocks. Signing is on by
            default, with the node identity or a generated key.
        vera_chain_id: Vera chain ID, for example ``"vera-test"``.
        vera_signer_key: Raw 32-byte secp256k1 private key that signs this
            node's Vera transactions; ``None`` for none.
        p2p_transport: P2P transport: ``"libp2p"`` (the default) or
            ``"iroh"``.
        iroh_relay_url: Iroh relay URL; empty for none.
        iroh_relay_mode: Iroh relay mode: ``"default"``, ``"disabled"`` or
            ``"custom"``; empty for the default.
        iroh_relay_urls_json: Relay URLs for the ``"custom"`` iroh relay
            mode, as a JSON array of strings.
        iroh_bind_address: Address the iroh endpoint binds to, for example
            ``"127.0.0.1"``; empty for any.
        iroh_bind_port: UDP port the iroh endpoint binds to; 0 lets the
            system pick.
        iroh_disable_discovery: Run iroh without peer discovery.
        iroh_discovery_origin_domain: DNS origin domain for iroh discovery;
            empty for the default.
        iroh_pkarr_relay_url: Pkarr relay URL iroh discovery publishes to;
            empty for the default.
        iroh_key_path: An iroh key file from before the node shared one peer
            key across transports, imported when the store has none.
        max_concurrent_dag_fetches: Most DAG fetches in flight at once; 0 for
            the default.
        max_concurrent_push_tasks: Most pushes to peers in flight at once; 0
            for the default.
        max_doc_sync_request_doc_ids: Most document IDs one document sync
            request may name; 0 for the default (1000).
        rate_limit_burst: Per-peer rate limit burst; 0 for the default.
        rate_limit_rate: Per-peer rate limit refill rate, in tokens per
            second; 0 for the default (50).
        replication_filter: Decides which replicated documents the node
            keeps: a :class:`DefraReplicationFilter`, or a function with the
            parameters of its ``keep``; ``None`` keeps them all.
        p2p_resource_memory_mib: Memory the libp2p resource manager allows,
            in MiB; 0 for the default.
        p2p_resource_file_descriptors: File descriptors the libp2p resource
            manager allows, used only with ``p2p_resource_memory_mib``; 0 for
            the default.
        p2p_max_streams_per_peer: Most streams one peer may hold open; 0 for
            the default.
        disable_p2p_listen: Run libp2p dial-only: it connects out but accepts
            no connections. Refused together with ``listening_addresses``.
    """

    def __init__(self) -> None:
        self.db_path = ""
        self.listening_addresses = ""
        self.replicator_retry_intervals = ""
        self.peers = ""
        self.identity = None
        self.in_memory = False
        self.disable_p2p = True
        self.disable_api = True
        self.enable_node_acp = False
        self.max_transaction_retries = 0
        self.store_type = ""
        self.badger_file_size = 0
        self.badger_encryption_key: Optional[bytes] = None
        self.enable_signing = False
        self.searchable_encryption_key: Optional[bytes] = None
        self.p2p_block_sync_timeout_ms = 0
        self.lens_pool_size = 0
        self.chunk_size = 0
        self.enable_pub_sub = False
        self.enable_relay = False
        self.enable_clear_backoff_on_retry = False
        self.p2p_private_key: Optional[bytes] = None
        self.http_address = ""
        self.http_allowed_origins = ""
        self.tls_cert_path = ""
        self.tls_key_path = ""
        self.http_read_timeout_ms = 0
        self.http_write_timeout_ms = 0
        self.http_idle_timeout_ms = 0
        self.document_acp_type = ""
        self.document_acp_path = ""
        self.remote_dac_log_id = ""
        self.remote_dac_grpc_address = ""
        self.remote_dac_comet_rpc_address = ""
        self.node_acp_path = ""
        self.disable_signing = False
        self.vera_chain_id = ""
        self.vera_signer_key: Optional[bytes] = None
        self.p2p_transport = ""
        self.iroh_relay_url = ""
        self.iroh_relay_mode = ""
        self.iroh_relay_urls_json = ""
        self.iroh_bind_address = ""
        self.iroh_bind_port = 0
        self.iroh_disable_discovery = False
        self.iroh_discovery_origin_domain = ""
        self.iroh_pkarr_relay_url = ""
        self.iroh_key_path = ""
        self.max_concurrent_dag_fetches = 0
        self.max_concurrent_push_tasks = 0
        self.max_doc_sync_request_doc_ids = 0
        self.rate_limit_burst = 0
        self.rate_limit_rate = 0.0
        self.replication_filter = None
        self.p2p_resource_memory_mib = 0
        self.p2p_resource_file_descriptors = 0
        self.p2p_max_streams_per_peer = 0
        self.disable_p2p_listen = False
