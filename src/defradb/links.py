# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraLinkEvents."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from . import _ops

if TYPE_CHECKING:
    from .node import DefraNode


class DefraLinkEvents:
    """Where a :class:`DefraLinkHost` reports what its radio does.

    The node makes one and hands it to :meth:`DefraLinkHost.attach`. Every
    method copies what it is given and returns at once, from any thread,
    except from inside a call DefraDB makes into the host. Once the node
    closes, each method does nothing and answers as for an unknown link.
    """

    #: :meth:`received`'s answer: the node took the bytes.
    RECEIVED_TAKEN = 0
    #: :meth:`received`'s answer: the node has no room. Keep the bytes and
    #: stop reading the link until :meth:`DefraLinkHost.resume` names it, then
    #: offer them again.
    RECEIVED_FULL = 1
    #: :meth:`received`'s answer: the node has no such link.
    RECEIVED_UNKNOWN = 2

    def __init__(self, node: "DefraNode", target: int):
        self._node = node
        self._target = target

    def _invalidate(self) -> None:
        """Stops reporting, before the node's handle is freed."""
        self._target = 0

    def node(self) -> "DefraNode":
        """The node these events go to, for calls outside DefraDB's callbacks,
        such as :meth:`DefraNode.notify_network_change`."""
        return self._node

    def discovered(self, device: int, peer_id: Optional[str]) -> None:
        """A device is in range, running the node ``peer_id``.

        Report every sighting: the node keeps each device's latest report,
        and ignores one whose ``peer_id`` is not a peer ID. Report each device
        (``discovered`` and :meth:`lost`) one call at a time, in the order the
        radio learned them: different devices may be reported from different
        threads at once, one device's reports may not overlap.

        :param device: the host's own token for the device, the same for as
            long as it stays the same device
        :param peer_id: the node ID the device advertises, 64 hex characters
        """
        target = self._target
        if target != 0 and peer_id is not None:
            _ops.link_discovered(target, device, peer_id)

    def lost(self, device: int) -> None:
        """``device`` is out of range.

        The node never misses a loss, even one a newer sighting follows before
        it looks. Report it for every device reported discovered once it goes
        out of range: the node keeps each device it was told of until then.
        Never at once with another report of the same device, as for
        :meth:`discovered`.

        :param device: the device's token
        """
        target = self._target
        if target != 0:
            _ops.link_lost(target, device)

    def opened(self, request: int, link: int) -> bool:
        """The channel :meth:`DefraLinkHost.open` asked for with ``request``
        is up, and the host names it ``link``.

        Call this once the channel can take bytes: :meth:`DefraLinkHost.send`
        may name ``link`` before it returns.

        :param request: the open request this answers
        :param link: the host's handle for the link, never used before
        :returns: whether the node took the link; when not (it has no room, or
            ``link`` names a link already open), close the channel and report
            nothing more of it
        """
        target = self._target
        return target != 0 and _ops.link_opened(target, request, link)

    def accepted(self, device: int, link: int) -> bool:
        """``device`` opened a channel to this node, and the host names it
        ``link``.

        As for :meth:`opened`: call this once the channel can take bytes, and
        close the channel when it answers ``False``.

        :param device: the device's token
        :param link: the host's handle for the link, never used before
        :returns: whether the node took the link
        """
        target = self._target
        return target != 0 and _ops.link_accepted(target, device, link)

    def open_failed(self, request: int) -> None:
        """The channel :meth:`DefraLinkHost.open` asked for could not be opened.

        :param request: the open request
        """
        target = self._target
        if target != 0:
            _ops.link_open_failed(target, request)

    def received(self, link: int, data: bytes) -> int:
        """``link`` received ``data``, which the node copies before this returns.

        Report bytes only once the call that opened ``link`` (:meth:`opened`
        or :meth:`accepted`) returned ``True``: hold what arrives before then
        and report it after, in order, since the far end may send the moment
        its own node takes the link.

        :param link: the link's handle
        :param data: the bytes, or any bytes-like object; a ``memoryview``
            slice reports part of a buffer, as Java's offset and length do
        :returns: :attr:`RECEIVED_TAKEN`, :attr:`RECEIVED_FULL` or
            :attr:`RECEIVED_UNKNOWN`
        """
        target = self._target
        if target == 0:
            return self.RECEIVED_UNKNOWN
        return _ops.link_received(target, link, data)

    def closed(self, link: int) -> None:
        """``link`` closed, whoever closed it.

        Report every link the node took exactly once, and only once the call
        that reported it open returned ``True``: hold a close that comes while
        that call is still running until it returns, then report it (or, when
        it returned ``False``, report nothing).

        :param link: the link's handle
        """
        target = self._target
        if target != 0:
            _ops.link_closed(target, link)
