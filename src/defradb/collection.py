# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraCollection."""

from __future__ import annotations

import json as _json
from typing import Optional, Sequence

from . import _ops
from .exceptions import DefraException
from .identity import DefraIdentity
from .options import DefraCollectionOptions


def _value(result) -> str:
    if result.status != 0:
        raise DefraException(result.error)
    return result.value


def _pointer(identity: Optional[DefraIdentity]) -> int:
    return 0 if identity is None else identity.get_pointer()


class DefraCollection:
    """A collection of a node or a transaction, as
    :meth:`DefraNode.get_collection_by_name` returns it.

    Its document and index methods work on this collection, through the store
    it came from: the node's, or the transaction's. Each method that takes
    ``identity`` runs as that identity; with ``None``, the default, it uses
    the node's default authorization context.
    """

    def __init__(self, ptr: int, name: str, collection_id: str, version_id: str):
        """A collection of the store ``ptr`` names.

        :param ptr: the node or transaction handle
        :param name: the collection's name
        :param collection_id: the collection's ID
        :param version_id: the collection version's ID
        """
        self._store = ptr
        self._name = name
        self._collection_id = collection_id
        self._version_id = version_id

    def _options(self) -> DefraCollectionOptions:
        options = DefraCollectionOptions()
        options.version = self._version_id
        options.collection_id = self._collection_id
        options.name = self._name
        return options

    def name(self) -> str:
        """Returns the collection's name."""
        return self._name

    def version_id(self) -> str:
        """Returns the collection version's ID."""
        return self._version_id

    def collection_id(self) -> str:
        """Returns the collection's ID."""
        return self._collection_id

    def __repr__(self) -> str:
        return "DefraCollection(%r, %r, %r)" % (self._name, self._collection_id, self._version_id)

    # -------------------------------------------------------------------------
    # Documents
    # -------------------------------------------------------------------------

    def add_document(
        self, json: str, is_encrypted: bool, encrypted_fields: str, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Adds a JSON document to this collection.

        :param json: document encoded as JSON
        :param is_encrypted: whether to encrypt the document
        :param encrypted_fields: comma-separated field names to encrypt
        """
        return _value(
            _ops.document_add(self._store, json, is_encrypted, encrypted_fields, self._options(), _pointer(identity))
        )

    def delete_document(self, doc_id: str, filter: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes the document matching an ID and optional filter.

        :param doc_id: document identifier
        :param filter: JSON filter that must match, or an empty string
        """
        return _value(_ops.document_delete(self._store, doc_id, filter, self._options(), _pointer(identity)))

    def get_document(self, doc_id: str, show_deleted: bool, identity: Optional[DefraIdentity] = None) -> str:
        """Returns a document by ID as JSON.

        :param doc_id: document identifier
        :param show_deleted: whether a deleted document may be returned
        """
        return _value(_ops.document_get(self._store, doc_id, show_deleted, self._options(), _pointer(identity)))

    def update_document(self, doc_id: str, filter: str, updater: str, identity: Optional[DefraIdentity] = None) -> str:
        """Updates the document matching an ID and optional filter.

        :param doc_id: document identifier
        :param filter: JSON filter that must match, or an empty string
        :param updater: JSON update expression
        """
        return _value(
            _ops.document_update(self._store, doc_id, filter, updater, self._options(), _pointer(identity))
        )

    def save_documents(
        self, json: str, is_encrypted: bool, encrypted_fields: str, identity: Optional[DefraIdentity] = None
    ) -> str:
        """Saves each document of a JSON array into this collection: added if
        new, updated if it exists.

        :param json: the documents, as a JSON array of objects
        :param is_encrypted: whether to encrypt every field
        :param encrypted_fields: comma-separated fields to encrypt, or an
            empty string
        """
        return _value(
            _ops.document_save_many(
                self._store, json, is_encrypted, encrypted_fields, self._options(), _pointer(identity)
            )
        )

    def purge_documents(self, doc_ids: Sequence[str], identity: Optional[DefraIdentity] = None) -> str:
        """Permanently removes documents of this collection and their history
        from this node only; nothing is replicated.

        :param doc_ids: the documents to remove
        :returns: the native JSON result, ``{"Count": n}``
        """
        if isinstance(doc_ids, str):
            raise TypeError("doc_ids must be a sequence of document IDs, not a str")
        ids = _json.dumps(list(doc_ids))
        return _value(_ops.document_purge(self._store, ids, self._options(), _pointer(identity)))

    # -------------------------------------------------------------------------
    # Indexes
    # -------------------------------------------------------------------------

    def delete_encrypted_index(self, collection_name: str, field_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes an encrypted index from a collection field.

        :param collection_name: collection name
        :param field_name: field name
        """
        return _value(_ops.encrypted_index_delete(self._store, collection_name, field_name, _pointer(identity)))

    def list_encrypted_indexes(self, collection_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Returns encrypted-index descriptions as JSON.

        :param collection_name: collection name
        """
        return _value(_ops.encrypted_index_list(self._store, collection_name, _pointer(identity)))

    def new_encrypted_index(self, collection_name: str, field_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Creates an encrypted index on a collection field.

        :param collection_name: collection name
        :param field_name: field name
        """
        return _value(_ops.encrypted_index_new(self._store, collection_name, field_name, None, _pointer(identity)))

    def delete_index(self, index_name: str, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes an index from this collection.

        :param index_name: index name
        """
        return _value(_ops.index_delete(self._store, index_name, self._options(), _pointer(identity)))

    def list_indexes(self, identity: Optional[DefraIdentity] = None) -> str:
        """Returns this collection's index descriptions as JSON."""
        return _value(_ops.index_list(self._store, self._options(), _pointer(identity)))

    def new_index(self, index_name: str, fields: str, is_unique: bool, identity: Optional[DefraIdentity] = None) -> str:
        """Creates an index on this collection.

        :param index_name: index name
        :param fields: comma-separated fields with optional ASC or DESC order
        :param is_unique: whether indexed values must be unique
        """
        return _value(
            _ops.index_new(self._store, index_name, fields, is_unique, None, self._options(), _pointer(identity))
        )
