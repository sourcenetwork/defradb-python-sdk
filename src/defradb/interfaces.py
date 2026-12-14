# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraRemoteSigner, DefraReplicationFilter, DefraPeerKeyring and DefraLinkHost.

The first two are single-method interfaces, as in the Java SDK. Wherever the
SDK takes one, it also takes a plain function with the same parameters, as
Java takes a lambda. DefraPeerKeyring and DefraLinkHost have several methods,
so each is always an instance.
"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from .links import DefraLinkEvents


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


class DefraLinkHost(ABC):
    """A radio that opens byte channels to nearby devices, such as Bluetooth
    LE L2CAP channels, which a node runs P2P over as local links.

    Set one as :attr:`DefraNodeInitOptions.link_host`. The node decides which
    devices get a link, proves who is on the other end, and frames its
    traffic: the host only finds devices, opens and accepts channels, and
    moves bytes. It reports what the radio does to the
    :class:`DefraLinkEvents` it is given in :meth:`attach`.

    The host names each link with a handle of its own, an integer from 0 to
    2**64 - 1 that it never reuses (a counter will do), and reports it with
    :meth:`DefraLinkEvents.opened` or :meth:`DefraLinkEvents.accepted` once
    the channel can take bytes. The node names only handles it was given.

    DefraDB calls :meth:`open`, :meth:`send`, :meth:`close` and
    :meth:`resume` on its network thread: each must return at once, be
    thread-safe, and must not call DefraDB (the node or
    :class:`DefraLinkEvents`) before it returns. Do that work on the host's
    own threads. An exception one of them raises is dropped, and loses that
    call only.
    """

    @abstractmethod
    def attach(self, events: "DefraLinkEvents") -> None:
        """The node has started: report to ``events`` from now on.

        Called on the thread that constructs the node, which may call
        DefraDB. An exception closes the node and fails its construction.

        :param events: where the radio's events go
        """

    @abstractmethod
    def detach(self) -> None:
        """The node is closing: stop the radio and close every channel.

        Nothing reported after this returns reaches the node. Called on the
        thread that closes the node, which may call DefraDB. The node closes
        even if this raises.
        """

    @abstractmethod
    def open(self, request: int, device: int) -> None:
        """Opens a channel to ``device``, a token the host gave in
        :meth:`DefraLinkEvents.discovered`.

        Answer later, from another thread, with
        :meth:`DefraLinkEvents.opened` naming ``request``, or
        :meth:`DefraLinkEvents.open_failed`.

        :param request: the open request, named again in the answer
        :param device: the device to open a channel to
        """

    @abstractmethod
    def send(self, link: int, data: bytes) -> bool:
        """Queues ``data`` on ``link``, without blocking.

        It may name a link whose :meth:`DefraLinkEvents.opened` or
        :meth:`DefraLinkEvents.accepted` has not returned yet.

        :param link: the link's handle
        :param data: the bytes to send
        :returns: whether the bytes were queued; ``False`` when the link's
            queue is full or the link is gone, and the bytes are dropped
        """

    @abstractmethod
    def close(self, link: int) -> None:
        """Closes ``link``; report it with :meth:`DefraLinkEvents.closed`
        once it is.

        :param link: the link's handle
        """

    @abstractmethod
    def resume(self, link: int) -> None:
        """The node has room again for what ``link`` receives, after
        :meth:`DefraLinkEvents.received` answered
        :attr:`DefraLinkEvents.RECEIVED_FULL`.

        :param link: the link's handle
        """
