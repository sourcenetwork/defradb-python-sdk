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

from typing import TYPE_CHECKING, Callable, List, Optional, Union

if TYPE_CHECKING:
    from .identity import DefraIdentity
    from .interfaces import DefraLinkHost, DefraPeerKeyring, DefraReplicationFilter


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


class DefraBackupExportOptions:
    """Options for :meth:`DefraNode.basic_export`, which writes a CAR block
    backup.

    Every attribute is optional: the defaults write a plaintext, full backup
    of every collection as the node's own caller. A file may be encrypted
    with age, either to ``recipients`` or with the passphrase in
    ``passphrase_file``, never both. Whoever writes the file encrypts it, so
    no key or passphrase is sent anywhere else.

    With node access control the caller needs the ``backup-export``
    permission; without it only a node in development mode exports. The
    permission is checked before any file these options name is opened.

    Attributes:
        identity: The :class:`DefraIdentity` the export runs as, or ``None``
            for none.
        collections: Names of the collections to export; empty exports every
            collection.
        include_keys: Whether to write encrypted documents' keys into the
            backup. A plaintext export that reaches an encrypted document is
            refused without it, and the keys it writes are in plaintext. An
            encrypted export (one with ``recipients`` or a
            ``passphrase_file``) always includes them, protected by the
            file's own encryption.
        parents: Paths of the parent chain, full backup first, for an
            incremental backup; empty writes a full one. Encrypted parents
            are opened with ``identity_file`` or ``passphrase_file``.
        recipients: age X25519 recipients (``age1...``) to encrypt the file
            to as it is written; empty for none. Never set together with
            ``passphrase_file``.
        passphrase_file: Path of a file holding the passphrase that encrypts
            the file as it is written, or ``None`` for none. Never set
            together with ``recipients``. The same passphrase also opens
            encrypted ``parents``. When none of ``recipients``, this and
            ``identity_file`` is given, DefraDB takes the passphrase from the
            process's ``DEFRA_BACKUP_PASSPHRASE`` instead, if it is set: in a
            process with that variable, such an export is encrypted.
        identity_file: Path of an age identity file (``AGE-SECRET-KEY-1...``
            lines) that opens the parents of an incremental export when they
            are encrypted, or ``None`` for none. When neither this nor
            ``passphrase_file`` is given, DefraDB takes the parents' keys
            from the process's ``DEFRA_BACKUP_IDENTITY`` or
            ``DEFRA_BACKUP_PASSPHRASE``, if set. Only read when ``parents``
            names a file.
    """

    def __init__(self) -> None:
        self.identity: Optional[DefraIdentity] = None
        self.collections: List[str] = []
        self.include_keys: bool = False
        self.parents: List[str] = []
        self.recipients: List[str] = []
        self.passphrase_file: Optional[str] = None
        self.identity_file: Optional[str] = None


class DefraBackupImportOptions:
    """Options for :meth:`DefraNode.basic_import`, which restores a CAR block
    backup.

    Whether the file is encrypted is read from its first bytes. An encrypted
    file needs the age identity it was encrypted to, or its passphrase; a
    plaintext file is refused if either is named here. A key that cannot
    open the file is refused before anything is written.

    With node access control the caller needs the ``backup-import``
    permission; without it only a node in development mode imports. The
    permission is checked before any file these options name is opened.

    Attributes:
        identity: The :class:`DefraIdentity` the import runs as, or ``None``
            for none.
        identity_file: Path of an age identity file (``AGE-SECRET-KEY-1...``
            lines) that opens an encrypted backup, or ``None`` for none. When
            it is given, ``passphrase_file`` is not read. When neither this
            nor a passphrase file is given, DefraDB takes the key from the
            process's ``DEFRA_BACKUP_IDENTITY`` or, failing that,
            ``DEFRA_BACKUP_PASSPHRASE``, if set. A key from the environment
            never stops a plaintext file from importing.
        passphrase_file: Path of a file holding the passphrase that opens an
            encrypted backup, or ``None`` for none.
    """

    def __init__(self) -> None:
        self.identity: Optional[DefraIdentity] = None
        self.identity_file: Optional[str] = None
        self.passphrase_file: Optional[str] = None


class DefraNodeInitOptions:
    """Configures the node :class:`DefraNode` creates.

    The defaults match the Java SDK's: an on-disk store, and P2P networking
    off (set ``disable_p2p`` to ``False`` to start it). P2P runs over pinc,
    DefraDB's only transport: a node binds one UDP address, and peers are
    named ``<peer id>@<udp address>``, the form
    :meth:`DefraNode.get_p2p_info` lists.

    Only the attributes below exist: setting any other, such as a libp2p or
    iroh option of an earlier release, raises ``AttributeError`` rather than
    being ignored.

    Attributes:
        db_path: Filesystem path for the database store.
        listening_addresses: The UDP address the pinc endpoint binds, one
            ``ip:port`` such as ``"127.0.0.1:0"``. Empty binds loopback on a
            port the OS picks, so only this host can connect;
            ``"0.0.0.0:<port>"`` listens on every interface.
        replicator_retry_intervals: Comma-separated whole seconds between
            replicator retries, the last one repeating; empty for the default.
        peers: Comma-separated pinc addresses (``<peer id>@<udp address>``)
            of peers to connect to once started.
        identity: Identity used by the node, or ``None`` if unspecified.
        in_memory: Whether the database store runs in memory.
        disable_p2p: Whether P2P networking is disabled.
        disable_api: Has no effect: the embedded node does not serve the HTTP
            API. Deprecated.
        enable_node_acp: Whether node access control is enabled.
        enable_development: Whether the node runs in development mode, as
            ``defradb start --development``: only then does it serve
            ``print_dump`` and ``acp_purge_nac``, and, on a node without node
            access control, ``basic_export`` and ``basic_import`` (with it,
            those need the ``backup-export`` and ``backup-import``
            permissions instead). Off by default.
        max_transaction_retries: Maximum number of retries per transaction;
            zero uses the DefraDB default.
        store_type: Store implementation: ``"regolith"`` (the default) or
            ``"memory"``; ``"badger"``, the Go name, means ``"regolith"``.
        badger_file_size: The store's compaction output target in bytes (the
            Go Badger value log file size); 0 for the default.
        badger_encryption_key: 32-byte key encrypting the store at rest, or
            ``None`` if encryption is disabled.
        enable_signing: Has no effect: blocks are signed by default.
            Deprecated: use ``disable_signing`` to turn block signing off.
        searchable_encryption_key: 32-byte key used for searchable
            encryption, or ``None`` if disabled.
        p2p_block_sync_timeout_ms: Milliseconds a P2P block sync may take
            before it is abandoned; 0 for the default (30 s).
        lens_pool_size: Lens runtime pool size. Not supported yet: must be 0.
        chunk_size: Blockstore chunk size; zero uses the DefraDB default.
        enable_pub_sub: Has no effect: a pinc node always runs topics, through
            ``pinc_hubs``. Kept from the Go GossipSub switch.
        enable_relay: Has no effect: a pinc node reaches a peer behind a NAT
            only through a hub started with ``defradb hub --relay``. Kept from
            the Go relay client switch, and reported back as set.
        enable_clear_backoff_on_retry: Clear dial backoff before retrying a
            replicator. Not supported yet: must be ``False``.
        p2p_private_key: The Ed25519 private key (its 32-byte seed, or seed
            and public key) the node's peer identity uses for this start, or
            ``None`` for the node's stored key. It is never recorded in the
            store.
        http_address: HTTP API address. Not supported: must be empty.
        http_allowed_origins: Comma-separated CORS origins. Not supported.
        tls_cert_path: HTTP TLS certificate path. Not supported.
        tls_key_path: HTTP TLS private key path. Not supported.
        http_read_timeout_ms: HTTP read timeout in milliseconds. Not
            supported.
        http_write_timeout_ms: HTTP write timeout in milliseconds. Not
            supported.
        http_idle_timeout_ms: HTTP idle timeout in milliseconds. Not
            supported.
        document_acp_type: Document ACP: ``"local"`` (the default).
        document_acp_path: Not supported: document ACP lives in the node's
            store. Must be empty.
        remote_dac_log_id: Unsupported remote ACP option: must be empty.
        remote_dac_grpc_address: Unsupported remote ACP option: must be
            empty.
        remote_dac_comet_rpc_address: Unsupported remote ACP option: must be
            empty.
        node_acp_path: Not supported: node ACP lives in the node's store.
            Must be empty.
        disable_signing: Run without signing blocks. Signing is on by
            default, with the node identity or a generated key.
        vera_chain_id: Unsupported remote ACP option: must be empty.
        vera_signer_key: Unsupported remote ACP option: must be ``None``.
        pinc_hubs: Comma-separated pinc hubs topics run through, each
            ``<peer id>@<udp address>``, at most four. Topic broadcasts and
            the KMS key exchange reach peers only through a hub.
        pinc_allowed_peers: Comma-separated peer IDs (64 lowercase hex
            characters each) allowed to open an inbound connection; empty
            admits every peer.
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
        peer_keyring: Keeps the node's peer key in a keystore the application
            owns instead of in the store: a :class:`DefraPeerKeyring`, or
            ``None`` for the store. A store started with a keyring is refused
            without one, and a store that already holds a plaintext peer key
            is refused with one. ``p2p_private_key``, when set, wins and
            leaves the keyring alone.
        link_host: A radio the node runs P2P over as local links to nearby
            devices: a :class:`DefraLinkHost`, or ``None`` for none. It needs
            P2P (``disable_p2p`` set to ``False``), and starts and stops with
            the node.
        max_links: Most local links open at once, 1 to 16; 0 for the default
            (4).
        query_timeout_secs: Seconds a query or mutation may spend preparing
            its inputs, and again on each attempt at running it; 0 for the
            default (30), a negative value for no limit.
        node_acp_owner: The DID that owns node access control, which the node
            enables at startup without holding the owner's key, or ``None``
            for none. Setting it enables node access control whatever
            ``enable_node_acp`` says. The owner is set only the first time
            node access control is set up on the store: a later start naming
            another keeps the first one.
    """

    __slots__ = (
        "db_path",
        "listening_addresses",
        "replicator_retry_intervals",
        "peers",
        "identity",
        "in_memory",
        "disable_p2p",
        "disable_api",
        "enable_node_acp",
        "enable_development",
        "max_transaction_retries",
        "store_type",
        "badger_file_size",
        "badger_encryption_key",
        "enable_signing",
        "searchable_encryption_key",
        "p2p_block_sync_timeout_ms",
        "lens_pool_size",
        "chunk_size",
        "enable_pub_sub",
        "enable_relay",
        "enable_clear_backoff_on_retry",
        "p2p_private_key",
        "http_address",
        "http_allowed_origins",
        "tls_cert_path",
        "tls_key_path",
        "http_read_timeout_ms",
        "http_write_timeout_ms",
        "http_idle_timeout_ms",
        "document_acp_type",
        "document_acp_path",
        "remote_dac_log_id",
        "remote_dac_grpc_address",
        "remote_dac_comet_rpc_address",
        "node_acp_path",
        "disable_signing",
        "vera_chain_id",
        "vera_signer_key",
        "pinc_hubs",
        "pinc_allowed_peers",
        "max_concurrent_dag_fetches",
        "max_concurrent_push_tasks",
        "max_doc_sync_request_doc_ids",
        "rate_limit_burst",
        "rate_limit_rate",
        "replication_filter",
        "peer_keyring",
        "link_host",
        "max_links",
        "query_timeout_secs",
        "node_acp_owner",
    )

    def __init__(self) -> None:
        self.db_path = ""
        self.listening_addresses = ""
        self.replicator_retry_intervals = ""
        self.peers = ""
        self.identity: Optional[DefraIdentity] = None
        self.in_memory = False
        self.disable_p2p = True
        self.disable_api = True
        self.enable_node_acp = False
        self.enable_development = False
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
        self.pinc_hubs = ""
        self.pinc_allowed_peers = ""
        self.max_concurrent_dag_fetches = 0
        self.max_concurrent_push_tasks = 0
        self.max_doc_sync_request_doc_ids = 0
        self.rate_limit_burst = 0
        self.rate_limit_rate = 0.0
        self.replication_filter: Union[DefraReplicationFilter, Callable[[str, str, str, str], bool], None] = None
        self.peer_keyring: Optional[DefraPeerKeyring] = None
        self.link_host: Optional[DefraLinkHost] = None
        self.max_links = 0
        self.query_timeout_secs = 0
        self.node_acp_owner: Optional[str] = None
