# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""One function per C API call the SDK makes, as the Java SDK's JNI wrapper
(nativewrapper.c) has one C function per native method: each converts its
arguments, fills the call's options struct, makes the call, and converts its
result. ``target`` is a handle to a node, a transaction, or the store a
collection belongs to; the C API takes any of them."""

from __future__ import annotations

import ctypes
from typing import Optional

from . import _capi
from ._callbacks import (
    ON_KEYRING_GET,
    ON_KEYRING_SET,
    ON_LINK_CLOSE,
    ON_LINK_OPEN,
    ON_LINK_RESUME,
    ON_LINK_SEND,
    ON_QUERY_RESULT,
    ON_REPLICATION_FILTER,
    ON_SIGN,
)
from ._native import (
    Buffers,
    C,
    DefraHandleResult,
    DefraResult,
    handle_result,
    refused,
    result,
    sized,
    utf8,
)
from .identity import DefraIdentity
from .options import DefraCollectionOptions, DefraNodeInitOptions


def _b(flag) -> int:
    return 1 if flag else 0


def _collection(options: Optional[DefraCollectionOptions]) -> dict:
    """The fields a DefraCollectionOptions sets in a call's options."""
    if options is None:
        raise TypeError("collection options must not be None")
    return {
        "collection_name": utf8(options.name),
        "collection_version_id": utf8(options.version),
        "collection_id": utf8(options.collection_id),
        "collection_get_inactive": _b(options.get_inactive),
    }


def _signing(options: DefraCollectionOptions) -> int:
    """0 for the node's default, 1 to sign, -1 not to: the C API's encoding of
    ``enable_signing``'s None, True and False."""
    if options.enable_signing is None:
        return 0
    return 1 if options.enable_signing else -1


# -----------------------------------------------------------------------------
# Access control
# -----------------------------------------------------------------------------


def acp_dac_policy_add(target: int, identity: int, policy: str) -> DefraResult:
    opts = _capi.DefraDacPolicyAddOptions(identity=identity)
    return result(sized(C.defra_acp_dac_policy_add_sized, target, utf8(policy), opts))


def _dac_relationship(fn, target, identity, collection_name, doc_id, relation, actor) -> DefraResult:
    opts = _capi.DefraDacRelationshipOptions(identity=identity)
    return result(sized(fn, target, utf8(collection_name), utf8(doc_id), utf8(relation), utf8(actor), opts))


def acp_dac_relationship_add(target, identity, collection_name, doc_id, relation, actor) -> DefraResult:
    return _dac_relationship(C.defra_acp_dac_relationship_add_sized, target, identity, collection_name, doc_id, relation, actor)


def acp_dac_relationship_delete(target, identity, collection_name, doc_id, relation, actor) -> DefraResult:
    return _dac_relationship(C.defra_acp_dac_relationship_delete_sized, target, identity, collection_name, doc_id, relation, actor)


def _nac(fn, target: int, identity: int) -> DefraResult:
    return result(sized(fn, target, _capi.DefraNacOptions(identity=identity)))


def acp_nac_disable(target: int, identity: int) -> DefraResult:
    return _nac(C.defra_acp_nac_disable_sized, target, identity)


def acp_nac_re_enable(target: int, identity: int) -> DefraResult:
    return _nac(C.defra_acp_nac_re_enable_sized, target, identity)


def acp_nac_status(target: int, identity: int) -> DefraResult:
    return _nac(C.defra_acp_nac_status_sized, target, identity)


def acp_nac_purge(target: int, identity: int) -> DefraResult:
    return _nac(C.defra_acp_nac_purge_sized, target, identity)


def _nac_relationship(fn, target, identity, relation, actor) -> DefraResult:
    opts = _capi.DefraNacRelationshipOptions(identity=identity)
    return result(sized(fn, target, utf8(relation), utf8(actor), opts))


def acp_nac_relationship_add(target, identity, relation, actor) -> DefraResult:
    return _nac_relationship(C.defra_acp_nac_relationship_add_sized, target, identity, relation, actor)


def acp_nac_relationship_delete(target, identity, relation, actor) -> DefraResult:
    return _nac_relationship(C.defra_acp_nac_relationship_delete_sized, target, identity, relation, actor)


def action_list(target: int, identity: int) -> DefraResult:
    return result(sized(C.defra_action_list_sized, target, _capi.DefraActionListOptions(identity=identity)))


# -----------------------------------------------------------------------------
# Backup, blocks and the store dump
# -----------------------------------------------------------------------------


def backup_export(
    target: int,
    filepath: str,
    identity: int,
    collections: str,
    format: str,
    include_keys: bool,
    parents: str,
    recipients: str,
    passphrase_file: Optional[str],
    identity_file: Optional[str],
) -> DefraResult:
    opts = _capi.DefraBackupExportOptions(
        identity=identity,
        collections=utf8(collections),
        format=utf8(format),
        include_keys=_b(include_keys),
        parents=utf8(parents),
        recipients=utf8(recipients),
        passphrase_file=utf8(passphrase_file),
        identity_file=utf8(identity_file),
    )
    return result(sized(C.defra_backup_export_sized, target, utf8(filepath), opts))


def backup_import(
    target: int, filepath: str, identity: int, identity_file: Optional[str], passphrase_file: Optional[str]
) -> DefraResult:
    opts = _capi.DefraBackupImportOptions(
        identity=identity, identity_file=utf8(identity_file), passphrase_file=utf8(passphrase_file)
    )
    return result(sized(C.defra_backup_import_sized, target, utf8(filepath), opts))


def block_verify(target: int, key_type: str, public_key: str, cid: str, identity: int) -> DefraResult:
    opts = _capi.DefraBlockVerifyOptions(identity=identity)
    return result(sized(C.defra_block_verify_sized, target, utf8(cid), utf8(key_type), utf8(public_key), opts))


def print_dump(target: int) -> DefraResult:
    return result(sized(C.defra_print_dump_sized, target, _capi.DefraPrintDumpOptions(identity=0)))


# -----------------------------------------------------------------------------
# Collections
# -----------------------------------------------------------------------------


def collection_add(target: int, sdl: str, identity: int) -> DefraResult:
    opts = _capi.DefraCollectionAddOptions(identity=identity)
    return result(sized(C.defra_collection_add_sized, target, utf8(sdl), opts))


def collection_describe(target: int, options: DefraCollectionOptions, identity: int) -> DefraResult:
    opts = _capi.DefraCollectionDescribeOptions(identity=identity, **_collection(options))
    return result(sized(C.defra_collection_describe_sized, target, opts))


def collection_patch(target: int, patch: str, lens_config: str, identity: int) -> DefraResult:
    opts = _capi.DefraCollectionPatchOptions(identity=identity, lens_config=utf8(lens_config))
    return result(sized(C.defra_collection_patch_sized, target, utf8(patch), opts))


def collection_set_active(target: int, options: DefraCollectionOptions, identity: int) -> DefraResult:
    version_id = _collection(options)["collection_version_id"]
    opts = _capi.DefraCollectionSetActiveOptions(identity=identity)
    return result(sized(C.defra_collection_set_active_sized, target, version_id, opts))


def collection_truncate(target: int, filter: Optional[str], options: DefraCollectionOptions, identity: int) -> DefraResult:
    opts = _capi.DefraCollectionTruncateOptions(identity=identity, filter_json=utf8(filter), **_collection(options))
    return result(sized(C.defra_collection_truncate_sized, target, opts))


def collection_delete(target: int, names: str, active_only: int, identity: int) -> DefraResult:
    opts = _capi.DefraCollectionDeleteOptions(identity=identity, active_only=active_only)
    return result(sized(C.defra_collection_delete_sized, target, utf8(names), opts))


# -----------------------------------------------------------------------------
# Documents
# -----------------------------------------------------------------------------


def document_add(target, json, encrypt, encrypted_fields, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentAddOptions(
        identity=identity,
        encrypt=_b(encrypt),
        encrypted_fields=utf8(encrypted_fields),
        signing=_signing(options),
        **_collection(options),
    )
    return result(sized(C.defra_document_add_sized, target, utf8(json), opts))


def document_save_many(target, json, encrypt, encrypted_fields, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentAddOptions(
        identity=identity,
        encrypt=_b(encrypt),
        encrypted_fields=utf8(encrypted_fields),
        signing=_signing(options),
        **_collection(options),
    )
    return result(sized(C.defra_document_save_many_sized, target, utf8(json), opts))


def document_delete(target, doc_id, filter, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentDeleteOptions(
        identity=identity,
        doc_id=utf8(doc_id),
        filter_json=utf8(filter),
        signing=_signing(options),
        **_collection(options),
    )
    return result(sized(C.defra_document_delete_sized, target, opts))


def document_get(target, doc_id, show_deleted, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentGetOptions(identity=identity, show_deleted=_b(show_deleted), **_collection(options))
    return result(sized(C.defra_document_get_sized, target, utf8(doc_id), opts))


def document_update(target, doc_id, filter, updater, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentUpdateOptions(
        identity=identity,
        doc_id=utf8(doc_id),
        filter_json=utf8(filter),
        signing=_signing(options),
        **_collection(options),
    )
    return result(sized(C.defra_document_update_sized, target, utf8(updater), opts))


def document_purge(target, doc_ids_json, options, identity) -> DefraResult:
    opts = _capi.DefraDocumentPurgeOptions(identity=identity, **_collection(options))
    return result(sized(C.defra_document_purge_sized, target, utf8(doc_ids_json), opts))


# -----------------------------------------------------------------------------
# Indexes
# -----------------------------------------------------------------------------


def encrypted_index_delete(target, collection_name, field_name, identity) -> DefraResult:
    opts = _capi.DefraEncryptedIndexDeleteOptions(identity=identity, collection_name=utf8(collection_name))
    return result(sized(C.defra_encrypted_index_delete_sized, target, utf8(field_name), opts))


def encrypted_index_list(target, collection_name, identity) -> DefraResult:
    opts = _capi.DefraEncryptedIndexListOptions(identity=identity, collection_name=utf8(collection_name))
    return result(sized(C.defra_encrypted_index_list_sized, target, opts))


def encrypted_index_new(target, collection_name, field_name, index_type, identity) -> DefraResult:
    opts = _capi.DefraEncryptedIndexNewOptions(
        identity=identity, collection_name=utf8(collection_name), index_type=utf8(index_type)
    )
    return result(sized(C.defra_encrypted_index_new_sized, target, utf8(field_name), opts))


def index_delete(target, name, options, identity) -> DefraResult:
    opts = _capi.DefraIndexDeleteOptions(identity=identity, **_collection(options))
    return result(sized(C.defra_index_delete_sized, target, utf8(name), opts))


def index_list(target, options, identity) -> DefraResult:
    opts = _capi.DefraIndexListOptions(identity=identity, **_collection(options))
    return result(sized(C.defra_index_list_sized, target, opts))


def index_new(target, name, fields, unique, vector_json, options, identity) -> DefraResult:
    opts = _capi.DefraIndexNewOptions(
        identity=identity, name=utf8(name), unique=_b(unique), vector_json=utf8(vector_json), **_collection(options)
    )
    return result(sized(C.defra_index_new_sized, target, utf8(fields), opts))


# -----------------------------------------------------------------------------
# Identities
# -----------------------------------------------------------------------------


def _identity_result(res) -> DefraHandleResult:
    return handle_result(res, "identity_ptr", C.defra_new_identity_result_free)


def identity_export_private_key(identity: int) -> DefraResult:
    return result(C.defra_identity_export_private_key(identity))


def identity_free(identity: int) -> None:
    C.defra_identity_free(identity)


def identity_new(key_type: str) -> DefraHandleResult:
    opts = _capi.DefraIdentityNewOptions(key_type=utf8(key_type))
    return _identity_result(sized(C.defra_identity_new_sized, opts))


def identity_new_from_private_key(private_key_hex: str) -> DefraHandleResult:
    with Buffers() as buffers:
        key = buffers.secret_text(private_key_hex)
        opts = _capi.DefraIdentityNewOptions(key_type=None)
        return _identity_result(sized(C.defra_identity_new_from_private_key_sized, key, opts))


def identity_did(identity: int) -> DefraResult:
    return result(C.defra_identity_did(identity))


def identity_from_bearer_token(did: str, bearer_token: str) -> DefraHandleResult:
    opts = _capi.DefraIdentityBearerOptions()
    return _identity_result(sized(C.defra_identity_new_from_bearer_token_sized, utf8(did), utf8(bearer_token), opts))


def identity_remote(did: str, key_type: str, public_key_hex: str, signer: int) -> DefraHandleResult:
    # The identity signs through ON_SIGN, which starts each signature on the
    # Python signer the handle names and returns at once.
    opts = _capi.DefraRemoteIdentityOptions()
    opts.key_type = utf8(key_type)
    opts.public_key_hex = utf8(public_key_hex)
    opts.signer_handle = signer
    opts.sign_async = ON_SIGN
    return _identity_result(sized(C.defra_identity_new_remote_sized, utf8(did), opts))


def node_identity(target: int) -> DefraResult:
    return result(C.defra_node_identity(target))


def node_set_identity(node: int, identity: int) -> DefraResult:
    return result(C.defra_node_set_identity(node, identity))


# -----------------------------------------------------------------------------
# Lenses and views
# -----------------------------------------------------------------------------


def lens_add(target, identity, config) -> DefraResult:
    return result(sized(C.defra_lens_add_sized, target, utf8(config), _capi.DefraLensOptions(identity=identity)))


def lens_list(target, identity) -> DefraResult:
    return result(sized(C.defra_lens_list_sized, target, _capi.DefraLensOptions(identity=identity)))


def lens_set(target, identity, src, dst, config) -> DefraResult:
    opts = _capi.DefraLensOptions(identity=identity)
    return result(sized(C.defra_lens_set_sized, target, utf8(src), utf8(dst), utf8(config), opts))


def view_add(target, query, sdl, transform_cid, identity) -> DefraResult:
    opts = _capi.DefraViewAddOptions(identity=identity, transform_cid=utf8(transform_cid))
    return result(sized(C.defra_view_add_sized, target, utf8(query), utf8(sdl), opts))


def view_refresh(target, options, identity) -> DefraResult:
    opts = _capi.DefraViewRefreshOptions(identity=identity, **_collection(options))
    return result(sized(C.defra_view_refresh_sized, target, opts))


# -----------------------------------------------------------------------------
# Nodes
# -----------------------------------------------------------------------------


def node_new(
    options: DefraNodeInitOptions, replication_filter: int, peer_keyring: int = 0, link_host: int = 0
) -> DefraHandleResult:
    with Buffers() as buffers:
        o = options
        opts = _capi.DefraNodeInitOptions()
        opts.db_path = utf8(o.db_path)
        opts.listening_addresses = utf8(o.listening_addresses)
        opts.replicator_retry_intervals = utf8(o.replicator_retry_intervals)
        opts.peers = utf8(o.peers)
        if o.identity is not None:
            opts.identity_ptr = _pointer(o.identity)
        opts.in_memory = _b(o.in_memory)
        opts.disable_p2p = _b(o.disable_p2p)
        opts.enable_node_acp = _b(o.enable_node_acp)
        opts.enable_development = _b(o.enable_development)
        opts.max_transaction_retries = o.max_transaction_retries

        opts.store_type = utf8(o.store_type)
        opts.store_file_size = o.badger_file_size
        opts.store_encryption_key, opts.store_encryption_key_len = buffers.bytes_of(o.badger_encryption_key, secret=True)

        # enable_signing, from Go's options, has no effect: false was Go's
        # default, which signs, and true asked for the same.
        opts.disable_signing = _b(o.disable_signing)
        opts.searchable_encryption_key, opts.searchable_encryption_key_len = buffers.bytes_of(
            o.searchable_encryption_key, secret=True
        )
        opts.p2p_block_sync_timeout_ms = o.p2p_block_sync_timeout_ms
        opts.lens_pool_size = o.lens_pool_size
        opts.chunk_size = o.chunk_size

        opts.enable_pub_sub = _b(o.enable_pub_sub)
        opts.enable_relay = _b(o.enable_relay)
        opts.enable_clear_backoff_on_retry = _b(o.enable_clear_backoff_on_retry)
        opts.p2p_private_key, opts.p2p_private_key_len = buffers.bytes_of(o.p2p_private_key, secret=True)

        opts.http_address = utf8(o.http_address)
        opts.http_allowed_origins = utf8(o.http_allowed_origins)
        opts.tls_cert_path = utf8(o.tls_cert_path)
        opts.tls_key_path = utf8(o.tls_key_path)
        opts.http_read_timeout_ms = o.http_read_timeout_ms
        opts.http_write_timeout_ms = o.http_write_timeout_ms
        opts.http_idle_timeout_ms = o.http_idle_timeout_ms

        opts.document_acp_type = utf8(o.document_acp_type)
        opts.document_acp_path = utf8(o.document_acp_path)
        opts.remote_dac_log_id = utf8(o.remote_dac_log_id)
        opts.remote_dac_grpc_address = utf8(o.remote_dac_grpc_address)
        opts.remote_dac_comet_rpc_address = utf8(o.remote_dac_comet_rpc_address)
        opts.node_acp_path = utf8(o.node_acp_path)

        opts.vera_chain_id = utf8(o.vera_chain_id)
        opts.vera_signer_key, opts.vera_signer_key_len = buffers.bytes_of(o.vera_signer_key, secret=True)
        opts.pinc_hubs = utf8(o.pinc_hubs)
        opts.pinc_allowed_peers = utf8(o.pinc_allowed_peers)
        opts.max_concurrent_dag_fetches = o.max_concurrent_dag_fetches
        opts.max_concurrent_push_tasks = o.max_concurrent_push_tasks
        opts.max_doc_sync_request_doc_ids = o.max_doc_sync_request_doc_ids
        opts.rate_limit_burst = o.rate_limit_burst
        opts.rate_limit_rate = o.rate_limit_rate
        if replication_filter != 0:
            opts.replication_filter = ON_REPLICATION_FILTER
            opts.replication_filter_context = replication_filter
        if peer_keyring != 0:
            opts.peer_keyring_get = ON_KEYRING_GET
            opts.peer_keyring_set = ON_KEYRING_SET
            opts.peer_keyring_context = peer_keyring
        if link_host != 0:
            opts.link_host_open = ON_LINK_OPEN
            opts.link_host_send = ON_LINK_SEND
            opts.link_host_close = ON_LINK_CLOSE
            opts.link_host_resume = ON_LINK_RESUME
            opts.link_host_context = link_host
        opts.max_links = o.max_links
        opts.query_timeout_secs = o.query_timeout_secs
        opts.node_acp_owner = utf8(o.node_acp_owner)

        return handle_result(sized(C.defra_node_new_sized, opts), "node_ptr", C.defra_new_node_result_free)


def node_close(node: int) -> DefraResult:
    return result(C.defra_node_close(node))


def node_options(node: int) -> DefraResult:
    return result(C.defra_node_options(node))


def version_get(full: bool, json: bool) -> DefraResult:
    return result(sized(C.defra_version_get_sized, _capi.DefraVersionOptions(full=_b(full), json=_b(json))))


# -----------------------------------------------------------------------------
# Local links
# -----------------------------------------------------------------------------


def link_discovered(node: int, device: int, peer_id: str) -> None:
    C.defra_link_discovered(node, device, utf8(peer_id))


def link_lost(node: int, device: int) -> None:
    C.defra_link_lost(node, device)


def link_opened(node: int, request: int, link: int) -> bool:
    return C.defra_link_open_succeeded(node, request, link) != 0


def link_accepted(node: int, device: int, link: int) -> bool:
    return C.defra_link_accepted(node, device, link) != 0


def link_open_failed(node: int, request: int) -> None:
    C.defra_link_open_failed(node, request)


def link_received(node: int, link: int, data) -> int:
    # Through memoryview, since bytes(n) of an int would be n zero bytes.
    data = data if isinstance(data, bytes) else memoryview(data).tobytes()
    pointer = ctypes.cast(ctypes.c_char_p(data), ctypes.POINTER(ctypes.c_uint8))
    return C.defra_link_received(node, link, pointer, len(data))


def link_closed(node: int, link: int) -> None:
    C.defra_link_closed(node, link)


# -----------------------------------------------------------------------------
# Peer-to-peer
# -----------------------------------------------------------------------------


def _p2p(fn, target: int, identity: int) -> DefraResult:
    return result(sized(fn, target, _capi.DefraP2POptions(identity=identity)))


def _p2p_names(fn, target: int, names: str, identity: int) -> DefraResult:
    return result(sized(fn, target, utf8(names), _capi.DefraP2POptions(identity=identity)))


def p2p_collection_add(target, collections, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_collection_add_sized, target, collections, identity)


def p2p_collection_delete(target, collections, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_collection_delete_sized, target, collections, identity)


def p2p_collection_list(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_collection_list_sized, target, identity)


def p2p_document_add(target, doc_ids, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_document_add_sized, target, doc_ids, identity)


def p2p_document_delete(target, doc_ids, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_document_delete_sized, target, doc_ids, identity)


def p2p_document_list(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_document_list_sized, target, identity)


def p2p_connect(target, addresses, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_connect_sized, target, addresses, identity)


def p2p_disconnect(target, addresses, identity) -> DefraResult:
    return _p2p_names(C.defra_p2p_disconnect_sized, target, addresses, identity)


def p2p_info(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_info_sized, target, identity)


def p2p_peer_list(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_peer_list_sized, target, identity)


def p2p_replicator_list(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_replicator_list_sized, target, identity)


def p2p_replicator_retry(target, identity) -> DefraResult:
    return _p2p(C.defra_p2p_replicator_retry_sized, target, identity)


def p2p_replicator_add(target, collections, addresses, filters_json, identity) -> DefraResult:
    opts = _capi.DefraReplicatorAddOptions(identity=identity, filters_json=utf8(filters_json))
    return result(sized(C.defra_p2p_replicator_add_sized, target, utf8(collections), utf8(addresses), opts))


def p2p_replicator_delete(target, collections, id, identity) -> DefraResult:
    opts = _capi.DefraReplicatorDeleteOptions(identity=identity, collections=utf8(collections))
    return result(sized(C.defra_p2p_replicator_delete_sized, target, utf8(id), opts))


# The sync calls take their timeout in milliseconds, 0 for none.


def p2p_sync_branchable(target, collection_id, timeout_ms, identity) -> DefraResult:
    opts = _capi.DefraP2PSyncOptions(identity=identity, timeout_ms=timeout_ms)
    return result(sized(C.defra_p2p_collection_sync_branchable_sized, target, utf8(collection_id), opts))


def p2p_sync_versions(target, version_ids, timeout_ms, identity) -> DefraResult:
    opts = _capi.DefraP2PSyncOptions(identity=identity, timeout_ms=timeout_ms)
    return result(sized(C.defra_p2p_collection_sync_versions_sized, target, utf8(version_ids), opts))


def p2p_document_sync(target, collection_name, doc_ids, timeout_ms, identity) -> DefraResult:
    opts = _capi.DefraP2PSyncOptions(identity=identity, timeout_ms=timeout_ms)
    return result(sized(C.defra_p2p_document_sync_sized, target, utf8(collection_name), utf8(doc_ids), opts))


def mobile_shareable_address(target, identity) -> DefraResult:
    return _p2p(C.defra_mobile_shareable_address_sized, target, identity)


def mobile_sync_status(target, identity) -> DefraResult:
    return _p2p(C.defra_mobile_sync_status_sized, target, identity)


def mobile_notify_network_change(target, identity) -> DefraResult:
    return _p2p(C.defra_mobile_notify_network_change_sized, target, identity)


def mobile_peer_details(target, peer_id, identity) -> DefraResult:
    return _p2p_names(C.defra_mobile_peer_details_sized, target, peer_id, identity)


# -----------------------------------------------------------------------------
# Queries, subscriptions, events and transactions
# -----------------------------------------------------------------------------


def _query_options(identity, operation_name, variables):
    return _capi.DefraQueryOptions(identity=identity, operation_name=utf8(operation_name), variables=utf8(variables))


def query_execute(target, query, identity, operation_name, variables) -> DefraResult:
    opts = _query_options(identity, operation_name, variables)
    return result(sized(C.defra_query_execute_sized, target, utf8(query), opts))


def query_execute_async(target, query, identity, operation_name, variables, handle) -> None:
    # The query's strings are read before the call returns; its result
    # reaches ON_QUERY_RESULT later.
    opts = _query_options(identity, operation_name, variables)
    sized(C.defra_query_execute_async_sized, target, utf8(query), ON_QUERY_RESULT, handle, opts)


def subscription_poll(id: str) -> DefraResult:
    return result(C.defra_subscription_poll(utf8(id)))


def subscription_close(id: str) -> DefraResult:
    return result(C.defra_subscription_close(utf8(id)))


def event_subscribe(target, names, identity) -> DefraResult:
    opts = _capi.DefraEventSubscribeOptions(identity=identity)
    return result(sized(C.defra_event_subscribe_sized, target, utf8(names), opts))


def transaction_create(node: int, read_only: bool) -> DefraHandleResult:
    opts = _capi.DefraTransactionOptions(read_only=_b(read_only))
    return handle_result(sized(C.defra_transaction_create_sized, node, opts), "txn_ptr", C.defra_new_txn_result_free)


def transaction_commit(txn: int) -> DefraResult:
    return result(C.defra_transaction_commit(txn))


def transaction_discard(txn: int) -> None:
    C.defra_transaction_discard(txn)


def batch_start(target, identity) -> DefraResult:
    return result(sized(C.defra_batch_start_sized, target, _capi.DefraBatchOptions(identity=identity)))


def batch_sign(target, identity) -> DefraResult:
    return result(sized(C.defra_batch_sign_sized, target, _capi.DefraBatchOptions(identity=identity)))


# -----------------------------------------------------------------------------
# Profiling: only in a library built with DefraDB's `profiling` feature
# -----------------------------------------------------------------------------

_NO_PROFILING = "profiling is not available: build DefraDB with its profiling feature"


def profiling_start(output_path: str) -> DefraResult:
    fn = getattr(C, "defra_profiling_start", None)
    if fn is None:
        return refused(_NO_PROFILING)
    return result(fn(utf8(output_path)))


def profiling_stop() -> DefraResult:
    fn = getattr(C, "defra_profiling_stop", None)
    if fn is None:
        return refused(_NO_PROFILING)
    return result(fn())


def _pointer(identity: Optional[DefraIdentity]) -> int:
    return 0 if identity is None else identity.get_pointer()
