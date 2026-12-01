# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraRemoteSigner, DefraReplicationFilter and DefraPeerKeyring.

The first two are single-method interfaces, as in the Java SDK. Wherever the
SDK takes one, it also takes a plain function with the same parameters, as
Java takes a lambda. DefraPeerKeyring has two methods, so it is always an
instance.
"""

from abc import ABC, abstractmethod
from typing import Optional


class DefraRemoteSigner(ABC):
    """Signs for an identity whose private key stays outside DefraDB.

    Register one with :meth:`DefraNode.identity_remote`.
    """

    @abstractmethod
    def sign(self, did: str, key_type: str, payload: bytes) -> bytes:
        """Signs ``payload`` for ``did``.

        Runs on an SDK thread, never on one of DefraDB's, so it may block (on
        a user prompt or a remote keystore, for example).

        :param did: the DID the identity was registered with
        :param key_type: its key type, for example ``secp256r1``
        :param payload: the exact bytes to sign
        :returns: the signature; for ECDSA keys (``secp256r1``,
            ``secp256k1``) an ASN.1 DER / X9.62 signature, not raw ``r || s``
        :raises DefraSignRetryableException: when the request did not reach
            the signer or its answer did not come back, so DefraDB may ask
            again; any other exception, or a ``None`` signature, fails it
        """


class DefraReplicationFilter(ABC):
    """Chooses which replicated documents a node keeps.

    Set one as :attr:`DefraNodeInitOptions.replication_filter`.
    """

    @abstractmethod
    def keep(self, collection_id: str, collection_name: str, doc_id: str, fields_json: str) -> bool:
        """Whether to keep a replicated document.

        Called on the node's database workers and network threads, from
        several threads at once: it must be thread-safe, must not block, and
        must not call back into DefraDB. One document may be asked about more
        than once, so it must decide from its arguments alone. An exception
        refuses the document: a filter fails closed.

        :param collection_id: the collection's ID, which stays the same
            across a rename
        :param collection_name: the collection's name
        :param doc_id: the document's ID
        :param fields_json: the values the document's commit writes, as a
            JSON object; an encrypted field, or one that has not arrived, is
            absent
        :returns: ``True`` to keep the document, ``False`` to refuse it
        """


class DefraPeerKeyring(ABC):
    """Keeps a node's peer key in a keystore the application owns (the
    platform keychain, an HSM-backed store) instead of in plaintext in the
    node's store.

    Set one as :attr:`DefraNodeInitOptions.peer_keyring`. The node reads its
    key under the name ``peer-key`` when it starts, and stores a new one there
    on its first start. Both methods run on the node's network thread while it
    starts: they must be quick, must not block on a prompt, must be
    thread-safe, and must not call back into DefraDB. An exception fails the
    node's start; it never falls back to the store. Use one keyring namespace
    per node.
    """

    @abstractmethod
    def get(self, name: str) -> Optional[bytes]:
        """The key stored under ``name``, or ``None`` when there is none.

        :param name: the key's name, for example ``peer-key``
        """

    @abstractmethod
    def set(self, name: str, key: bytes) -> None:
        """Stores ``key`` under ``name``, replacing any key stored there.

        :param name: the key's name, for example ``peer-key``
        :param key: the key's bytes
        """
