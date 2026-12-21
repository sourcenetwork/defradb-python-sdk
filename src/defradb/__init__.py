# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Embed DefraDB in Python applications.

The SDK mirrors the DefraDB Java SDK: the same classes, with the same
methods in snake_case, over the C API of defradb.rs, the Rust implementation
of DefraDB. Start with :class:`DefraNode`.
"""

from .collection import DefraCollection
from .exceptions import DefraException, DefraSignRetryableException
from .identity import DefraIdentity
from .interfaces import DefraLinkHost, DefraPeerKeyring, DefraRemoteSigner, DefraReplicationFilter
from .links import DefraLinkEvents
from .node import DefraNode
from .options import DefraBackupExportOptions, DefraBackupImportOptions, DefraCollectionOptions, DefraNodeInitOptions
from .transaction import DefraTransaction

__all__ = [
    "DefraBackupExportOptions",
    "DefraBackupImportOptions",
    "DefraCollection",
    "DefraCollectionOptions",
    "DefraException",
    "DefraIdentity",
    "DefraLinkEvents",
    "DefraLinkHost",
    "DefraNode",
    "DefraNodeInitOptions",
    "DefraPeerKeyring",
    "DefraRemoteSigner",
    "DefraReplicationFilter",
    "DefraSignRetryableException",
    "DefraTransaction",
]
