# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraTransaction."""

from __future__ import annotations

from typing import Optional

from . import _ops
from ._target import _Target, _value
from .identity import DefraIdentity
from .options import DefraCollectionOptions


class DefraTransaction(_Target):
    """A DefraDB transaction, from :meth:`DefraNode.transaction_create`.

    It has the node's collection, document, index, lens, view, access control
    and query methods; their writes become visible when :meth:`commit`
    succeeds, and are dropped by :meth:`discard`. Each method that takes
    ``identity`` runs as that identity; with ``None``, the default, it uses
    the node's default authorization context.
    """

    def __init__(self, ptr: int):
        """Wraps the native transaction handle ``ptr``."""
        self._target = ptr

    def get_pointer(self) -> int:
        """Returns the underlying native pointer."""
        return self._target

    def commit(self) -> str:
        """Commits the transaction."""
        return _value(_ops.transaction_commit(self._target))

    def discard(self) -> None:
        """Discards the transaction and its writes."""
        _ops.transaction_discard(self._target)

    def truncate_collection(self, options: DefraCollectionOptions, identity: Optional[DefraIdentity] = None) -> str:
        """Deletes every document in the selected collection.

        Truncation is not transactional: it applies immediately, and stands
        if the transaction is discarded.

        :param options: collection selector and operation options
        """
        return super().truncate_collection(options, identity)
