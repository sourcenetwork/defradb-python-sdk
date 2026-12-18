# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""The methods DefraNode and DefraTransaction share.

The C API takes a node's or a transaction's handle alike, so the Java SDK's
DefraNode and DefraTransaction declare the same methods over the same
natives. Here they are written once, in this base class, on ``_target``.

Each method that takes ``identity`` runs as that :class:`DefraIdentity`; with
``None``, the default, it uses the node's default authorization context, as
the Java overloads without an identity do.
"""

from __future__ import annotations

import json
import warnings
from concurrent.futures import Future
from typing import Optional, Sequence, Union

from . import _callbacks, _ops
from ._durations import timeout as _timeout
from ._native import DefraResult
from .collection import DefraCollection
from .exceptions import DefraException
from .identity import DefraIdentity
from .options import DefraBackupExportOptions, DefraBackupImportOptions, DefraCollectionOptions


def _value(result: DefraResult) -> str:
    if result.status != 0:
        raise DefraException(result.error)
    return result.value


def _pointer(identity: Optional[DefraIdentity]) -> int:
    return 0 if identity is None else identity.get_pointer()


def _joined(values: Optional[Sequence[str]]) -> str:
    """The comma-separated list the C API takes; empty for None or none."""
    return ",".join(values) if values else ""


def _purge_ids(doc_ids: Sequence[str]) -> str:
    if isinstance(doc_ids, str):
        raise TypeError("doc_ids must be a sequence of document IDs, not a str")
    return json.dumps(list(doc_ids))


class _Target:
    _target: int

    # -------------------------------------------------------------------------
    # Access control
    # -------------------------------------------------------------------------

    def acp_add_dac_policy(self, policy: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds a document access-control policy.

        :param policy: policy definition encoded as JSON
        """
        return _value(_ops.acp_dac_policy_add(self._target, _pointer(identity), policy))

    def acp_add_dac_actor_relationship(
        self, collection: str, doc_id: str, relation: str, actor: str, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Adds an actor relationship to a document access-control policy.

        :param collection: collection name
        :param doc_id: document identifier
        :param relation: relationship name
        :param actor: actor DID
        """
        return _value(_ops.acp_dac_relationship_add(self._target, _pointer(identity), collection, doc_id, relation, actor))

    def acp_delete_dac_actor_relationship(
        self, collection: str, doc_id: str, relation: str, actor: str, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Deletes an actor relationship from a document access-control policy.

        :param collection: collection name
        :param doc_id: document identifier
        :param relation: relationship name
        :param actor: actor DID
        """
        return _value(_ops.acp_dac_relationship_delete(self._target, _pointer(identity), collection, doc_id, relation, actor))

    def acp_disable_nac(self, identity: Optional[DefraIdentity] = None) -> str:
        """Disables node access control."""
        return _value(_ops.acp_nac_disable(self._target, _pointer(identity)))

    def acp_re_enable_nac(self, identity: Optional[DefraIdentity] = None) -> str:
        """Re-enables node access control."""
        return _value(_ops.acp_nac_re_enable(self._target, _pointer(identity)))

    def acp_add_nac_actor_relationship(self, relation: str, actor: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds an actor relationship to the node access-control policy.

        :param relation: relationship name
        :param actor: actor DID
        """
        return _value(_ops.acp_nac_relationship_add(self._target, _pointer(identity), relation, actor))

    def acp_delete_nac_actor_relationship(self, relation: str, actor: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes an actor relationship from the node access-control policy.

        :param relation: relationship name
        :param actor: actor DID
        """
        return _value(_ops.acp_nac_relationship_delete(self._target, _pointer(identity), relation, actor))

    def acp_get_nac_status(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns the node access-control status as JSON."""
        return _value(_ops.acp_nac_status(self._target, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Backup, blocks and the store dump
    # -------------------------------------------------------------------------

    def basic_export(
        self,
        filepath: str,
        collections: Union[None, Sequence[str], DefraBackupExportOptions] = None,
        format: str = "",
        pretty: bool = False,
    ) -> None:
        """Exports a CAR block backup of the data, or of some collections, to
        a file.

        The file is written to ``<filepath>.temp`` as the export produces it,
        and renamed to ``filepath`` once whole; a failed export leaves no
        file. See :class:`DefraBackupExportOptions` for incremental backups,
        encryption, and the permission an export needs. DefraDB refuses
        backups in a transaction.

        A plaintext export that reaches an encrypted document is refused
        unless :attr:`DefraBackupExportOptions.include_keys` is set.

        :param filepath: path to the file to export to
        :param collections: a :class:`DefraBackupExportOptions`, or the names
            of the collections to export as a plaintext backup; every
            collection is exported if empty or None
        :param format: deprecated: empty or ``"car"``, the only format;
            ``"json"`` is refused
        :param pretty: deprecated: has no effect, as a block backup has no
            layout to choose
        """
        if format or pretty:
            warnings.warn(
                "basic_export's format and pretty are deprecated: exports are CAR block backups",
                DeprecationWarning,
                stacklevel=2,
            )
        if isinstance(collections, DefraBackupExportOptions):
            options = collections
        else:
            options = DefraBackupExportOptions()
            options.collections = list(collections) if collections else []
        _value(
            _ops.backup_export(
                self._target,
                filepath,
                _pointer(options.identity),
                _joined(options.collections),
                format,
                options.include_keys,
                _joined(options.parents),
                _joined(options.recipients),
                options.passphrase_file,
                options.identity_file,
            )
        )

    def basic_import(self, filepath: str, options: Optional[DefraBackupImportOptions] = None) -> None:
        """Imports a CAR block backup from a file, decrypting it if it is
        encrypted.

        See :class:`DefraBackupImportOptions` for the keys an encrypted file
        needs and the permission an import needs. DefraDB refuses backups in
        a transaction.

        :param filepath: path to the file to import, which must be accessible
            to the node
        :param options: the import's options, or None for a plaintext file
            and no identity
        """
        if options is None:
            options = DefraBackupImportOptions()
        _value(
            _ops.backup_import(
                self._target,
                filepath,
                _pointer(options.identity),
                options.identity_file,
                options.passphrase_file,
            )
        )

    def verify_block_signature(
        self, key_type: str, public_key: str, cid: str, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Verifies the signature of a block.

        :param key_type: key type supported by DefraDB
        :param public_key: public key encoded as hexadecimal
        :param cid: content identifier of the block
        """
        return _value(_ops.block_verify(self._target, key_type, public_key, cid, _pointer(identity)))

    def print_dump(self) -> None:
        """Logs the entire contents of the node's store.

        It is likely unwise to call this on a large database. Only a node in
        development mode (:attr:`DefraNodeInitOptions.enable_development`)
        allows it.
        """
        _value(_ops.print_dump(self._target))

    # -------------------------------------------------------------------------
    # Collections
    # -------------------------------------------------------------------------

    def add_collection(self, sdl: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds collection definitions from Schema Definition Language (SDL).

        :param sdl: Schema Definition Language (SDL) collection definition
        """
        return _value(_ops.collection_add(self._target, sdl, _pointer(identity)))

    def describe_collection(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Returns matching collection descriptions as JSON.

        :param options: collection selector and operation options
        """
        return _value(_ops.collection_describe(self._target, options, _pointer(identity)))

    def patch_collection(self, patch: str, lens_config: str, identity: Optional[DefraIdentity] = None) -> str:
        """Applies a schema patch and optional migration lens configuration.

        :param patch: schema patch encoded as JSON
        :param lens_config: migration lens configuration, or an empty string
        """
        return _value(_ops.collection_patch(self._target, patch, lens_config, _pointer(identity)))

    def set_active_collection(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Makes the selected collection version active.

        :param options: collection selector and operation options
        """
        return _value(_ops.collection_set_active(self._target, options, _pointer(identity)))

    def truncate_collection(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes every document in the selected collection.

        :param options: collection selector and operation options
        """
        return _value(_ops.collection_truncate(self._target, None, options, _pointer(identity)))

    def get_collection_by_name(self, name: str, identity: Optional[DefraIdentity] = None) -> DefraCollection:
        """Returns a handle for the active collection with the given name.

        :param name: collection name
        :returns: a handle to the active collection
        """
        options = DefraCollectionOptions()
        options.name = name
        described = _value(_ops.collection_describe(self._target, options, _pointer(identity)))
        try:
            collections = json.loads(described)
            if len(collections) == 0:
                raise DefraException("Collection with name '%s' not found" % name)
            first = collections[0]
            collection_id = first["CollectionID"]
            version_id = first["VersionID"]
        except (ValueError, TypeError, KeyError, IndexError) as error:
            raise DefraException(str(error)) from error
        return DefraCollection(self._target, name, collection_id, version_id)

    # -------------------------------------------------------------------------
    # Documents
    # -------------------------------------------------------------------------

    def add_document(
        self,
        json: str,
        is_encrypted: bool,
        encrypted_fields: str,
        options: DefraCollectionOptions,
        identity: Optional[DefraIdentity] = None,
    ) -> str:
        """Adds a JSON document to the selected collection.

        :param json: document encoded as JSON
        :param is_encrypted: whether to encrypt the document
        :param encrypted_fields: comma-separated field names to encrypt
        :param options: collection selector and operation options
        """
        return _value(_ops.document_add(self._target, json, is_encrypted, encrypted_fields, options, _pointer(identity)))

    def delete_document(
        self, doc_id: str, filter: str, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Deletes the document matching an ID and optional filter.

        :param doc_id: document identifier
        :param filter: JSON filter that must match, or an empty string
        :param options: collection selector and operation options
        """
        return _value(_ops.document_delete(self._target, doc_id, filter, options, _pointer(identity)))

    def get_document(
        self, doc_id: str, show_deleted: bool, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Returns a document by ID as JSON.

        :param doc_id: document identifier
        :param show_deleted: whether a deleted document may be returned
        :param options: collection selector and operation options
        """
        return _value(_ops.document_get(self._target, doc_id, show_deleted, options, _pointer(identity)))

    def update_document(
        self,
        doc_id: str,
        filter: str,
        updater: str,
        options: DefraCollectionOptions,
        identity: Optional[DefraIdentity] = None,
    ) -> str:
        """Updates the document matching an ID and optional filter.

        :param doc_id: document identifier
        :param filter: JSON filter that must match, or an empty string
        :param updater: JSON update expression
        :param options: collection selector and operation options
        """
        return _value(_ops.document_update(self._target, doc_id, filter, updater, options, _pointer(identity)))

    def save_documents(
        self,
        json: str,
        is_encrypted: bool,
        encrypted_fields: str,
        options: DefraCollectionOptions,
        identity: Optional[DefraIdentity] = None,
    ) -> str:
        """Saves each document of a JSON array: added if new, updated if it exists.

        :param json: the documents, as a JSON array of objects
        :param is_encrypted: whether to encrypt every field
        :param encrypted_fields: comma-separated fields to encrypt, or an
            empty string
        :param options: the collection to save into
        """
        return _value(
            _ops.document_save_many(self._target, json, is_encrypted, encrypted_fields, options, _pointer(identity))
        )

    def purge_documents(
        self, doc_ids: Sequence[str], options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Permanently removes documents and their history from this node
        only; nothing is replicated. A document ID that names no document is
        skipped.

        :param doc_ids: the documents to remove
        :param options: the collection holding them
        :returns: the native JSON result, ``{"Count": n}``
        """
        return _value(_ops.document_purge(self._target, _purge_ids(doc_ids), options, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Indexes
    # -------------------------------------------------------------------------

    def delete_encrypted_index(self, collection_name: str, field_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes an encrypted index from a collection field.

        :param collection_name: collection name
        :param field_name: field name
        """
        return _value(_ops.encrypted_index_delete(self._target, collection_name, field_name, _pointer(identity)))

    def list_encrypted_indexes(self, collection_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Returns encrypted-index descriptions as JSON.

        :param collection_name: collection name
        """
        return _value(_ops.encrypted_index_list(self._target, collection_name, _pointer(identity)))

    def new_encrypted_index(self, collection_name: str, field_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Creates an encrypted index on a collection field.

        :param collection_name: collection name
        :param field_name: field name
        """
        return _value(_ops.encrypted_index_new(self._target, collection_name, field_name, None, _pointer(identity)))

    def delete_index(self, index_name: str, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes an index from the selected collection.

        :param index_name: index name
        :param options: collection selector and operation options
        """
        return _value(_ops.index_delete(self._target, index_name, options, _pointer(identity)))

    def list_indexes(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Returns index descriptions for the selected collection as JSON.

        :param options: collection selector and operation options
        """
        return _value(_ops.index_list(self._target, options, _pointer(identity)))

    def new_index(
        self,
        index_name: str,
        fields: str,
        is_unique: bool,
        options: DefraCollectionOptions,
        identity: Optional[DefraIdentity] = None,
    ) -> str:
        """Creates an index on the selected collection.

        :param index_name: index name
        :param fields: comma-separated fields with optional ASC or DESC order
        :param is_unique: whether indexed values must be unique
        :param options: collection selector and operation options
        """
        return _value(_ops.index_new(self._target, index_name, fields, is_unique, None, options, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Identity, lenses and views
    # -------------------------------------------------------------------------

    def get_node_identity(self) -> str:
        """Returns the public identity of the node as JSON."""
        return _value(_ops.node_identity(self._target))

    def add_lens(self, cfg: str, identity: Optional[DefraIdentity] = None) -> str:
        """Adds a lens from its configuration.

        :param cfg: lens configuration encoded as JSON
        """
        return _value(_ops.lens_add(self._target, _pointer(identity), cfg))

    def list_lenses(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns registered lens descriptions as JSON."""
        return _value(_ops.lens_list(self._target, _pointer(identity)))

    def set_lens(self, src: str, dst: str, cfg: str, identity: Optional[DefraIdentity] = None) -> str:
        """Sets a migration lens between collection versions.

        :param src: source collection version identifier
        :param dst: destination collection version identifier
        :param cfg: lens configuration encoded as JSON
        """
        return _value(_ops.lens_set(self._target, _pointer(identity), src, dst, cfg))

    def add_view(self, query: str, sdl: str, transform_cid: str, identity: Optional[DefraIdentity] = None) -> str:
        """Creates a view from a query, SDL, and optional transform.

        :param query: GraphQL query
        :param sdl: Schema Definition Language (SDL) collection definition
        :param transform_cid: content identifier of the view transform, or an
            empty string
        """
        return _value(_ops.view_add(self._target, query, sdl, transform_cid, _pointer(identity)))

    def refresh_view(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Refreshes the selected view.

        :param options: collection selector and operation options
        """
        return _value(_ops.view_refresh(self._target, options, _pointer(identity)))

    # -------------------------------------------------------------------------
    # Queries and batch signing
    # -------------------------------------------------------------------------

    def execute_query(
        self, query: str, operation_name: str = "", variables: str = "", identity: Optional[DefraIdentity] = None
    ) -> str:
        """Executes a GraphQL query and returns its result as JSON.

        :param query: GraphQL query
        :param operation_name: GraphQL operation name, or an empty string
        :param variables: GraphQL variables encoded as JSON, or an empty string
        """
        return _value(_ops.query_execute(self._target, query, _pointer(identity), operation_name, variables))

    def execute_query_async(
        self, query: str, operation_name: str = "", variables: str = "", identity: Optional[DefraIdentity] = None
    ) -> Future:
        """Executes a GraphQL request without blocking the calling thread.

        :param query: the GraphQL request
        :param operation_name: the operation to run, or an empty string
        :param variables: the variables as a JSON object, or an empty string
        :returns: a :class:`concurrent.futures.Future` completed with the JSON
            response, or with a :class:`DefraException`
        """
        target, pointer = self._target, _pointer(identity)
        return _callbacks.query(
            lambda handle: _ops.query_execute_async(target, query, pointer, operation_name, variables, handle)
        )

    def batch_start(self, identity: Optional[DefraIdentity] = None) -> str:
        """Starts collecting the blocks the caller's writes create, so that
        :meth:`batch_sign` signs them together.

        :returns: the native JSON result
        """
        return _value(_ops.batch_start(self._target, _pointer(identity)))

    def batch_sign(self, identity: Optional[DefraIdentity] = None) -> str:
        """Signs the blocks collected since :meth:`batch_start`.

        :returns: the native JSON result
        """
        return _value(_ops.batch_sign(self._target, _pointer(identity)))
