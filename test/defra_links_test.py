# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Two nodes that know nothing of each other's addresses, joined by an
in-memory radio through the link API: they prove each other over a link and
connect over it, which each one's peer details name. As the Java SDK's
DefraLinksTest, plus how a link host starts, stops and is refused.

Run: python3 test/defra_links_test.py (with the SDK installed or on PYTHONPATH).
"""

import json
import threading
import time
from collections import deque

from defradb import DefraException, DefraLinkEvents, DefraLinkHost, DefraNode, DefraNodeInitOptions


class Host(DefraLinkHost):
    """A radio that carries out what its node asks on the test's pump thread,
    never inside a call."""

    def __init__(self):
        self.opens = deque()
        self.sends = deque()
        self.closes = deque()
        self.pairs = {}
        self.links = None
        self.detached = False
        # The last link handle this host gave out.
        self.handles = 0

    def attach(self, events):
        self.links = events

    def detach(self):
        self.detached = True

    def open(self, request, device):
        self.opens.append((request, device))

    def send(self, link, data):
        self.sends.append((link, data))
        return True

    def close(self, link):
        self.closes.append(link)

    def resume(self, link):
        pass  # Held sends are offered again on every pass.


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def pump(hosts):
    for mine, theirs in (hosts, hosts[::-1]):
        while mine.opens:
            request, _device = mine.opens.popleft()
            # The channel takes bytes at both ends before either node hears of
            # it, each end under its own host's handle.
            mine.handles += 1
            theirs.handles += 1
            us, them = mine.handles, theirs.handles
            mine.pairs[us] = them
            theirs.pairs[them] = us
            check(theirs.links.accepted(1, them) is True, "the far end was refused")
            check(mine.links.opened(request, us) is True, "the near end was refused")
            check(theirs.links.accepted(2, them) is False, "a handle already open was taken again")
        while mine.sends:
            link, data = mine.sends[0]
            them = mine.pairs.get(link)
            if them is not None and theirs.links.received(them, data) == DefraLinkEvents.RECEIVED_FULL:
                break
            mine.sends.popleft()
        while mine.closes:
            link = mine.closes.popleft()
            them = mine.pairs.get(link)
            if them is not None:
                mine.links.closed(link)
                theirs.links.closed(them)


def options_with(host, **fields):
    options = DefraNodeInitOptions()
    options.in_memory = True
    options.disable_p2p = False
    options.disable_signing = True
    options.listening_addresses = "127.0.0.1:0"
    options.link_host = host
    for name, value in fields.items():
        setattr(options, name, value)
    return options


def peer_id(node):
    info = node.get_p2p_info()
    address = json.loads(info)[0]
    found, at, _ = address.partition("@")
    # A peer id is a 64-hex key, which newer DefraDB prefixes with its key
    # type (``04.<key>``); the whole id names the peer either way.
    key = found.rpartition(".")[2]
    check(at and len(key) == 64, "no P2P address in " + info)
    return found


def wait_for_link(node, peer):
    deadline = time.monotonic() + 20
    details = ""
    while time.monotonic() < deadline:
        details = node.get_peer_details(peer)
        if '"path":"link"' in details:
            return
        time.sleep(0.02)
    raise AssertionError("no link to %s: %s" % (peer, details))


def nodes_connect_over_a_link():
    hosts = (Host(), Host())
    nodes = [DefraNode(options_with(host)) for host in hosts]
    for host, node in zip(hosts, nodes):
        check(host.links is not None and host.links.node() is node, "a host was not attached to its node")
    ids = [peer_id(node) for node in nodes]

    done = threading.Event()
    errors = []

    def radio():
        try:
            while not done.is_set():
                pump(hosts)
                time.sleep(0.001)
        except BaseException as error:  # noqa: B902 - reported by the main thread
            errors.append(error)

    thread = threading.Thread(target=radio, name="test-radio", daemon=True)
    thread.start()

    # A malformed peer ID is ignored, and changes nothing.
    hosts[0].links.discovered(2, "not a peer id")
    hosts[0].links.discovered(2, None)
    hosts[0].links.discovered(1, ids[1])
    hosts[1].links.discovered(1, ids[0])
    try:
        wait_for_link(nodes[0], ids[1])
        wait_for_link(nodes[1], ids[0])
    finally:
        done.set()
        thread.join()
        if errors:
            raise errors[0]

    links = hosts[0].links
    check(links.received(99, memoryview(b"abc")[1:]) == DefraLinkEvents.RECEIVED_UNKNOWN, "an unknown link took bytes")
    try:
        links.received(1, 5)
        raise AssertionError("an int was taken as bytes")
    except TypeError:
        pass
    links.open_failed(99)
    links.lost(1)
    for node in nodes:
        node.close()
    check(all(host.detached for host in hosts), "a host was not detached")
    check(links.received(1, b"\0") == DefraLinkEvents.RECEIVED_UNKNOWN, "links answered after their node closed")
    check(links.opened(1, 100) is False and links.accepted(1, 100) is False, "a closed node took a link")


def refused(expected, options):
    try:
        DefraNode(options).close()
    except DefraException as error:
        check(expected in str(error), 'refused with "%s", expected "%s"' % (error, expected))
    else:
        raise AssertionError('expected a refusal containing "%s"' % expected)
    check(options.link_host.links is None, "a host was attached to a node that did not start")


class FailingHost(Host):
    def __init__(self, fails):
        super().__init__()
        self.fails = fails

    def attach(self, events):
        super().attach(events)
        if self.fails == "attach":
            raise OSError("no radio")

    def detach(self):
        super().detach()
        if self.fails == "detach":
            raise OSError("the radio did not stop")


def a_failing_host():
    # A host that cannot start fails the node.
    host = FailingHost("attach")
    try:
        DefraNode(options_with(host))
        raise AssertionError("a node started without its radio")
    except OSError:
        pass
    check(host.links.accepted(1, 1) is False, "a node that failed to start took a link")

    # A host that cannot stop says so, and its node closes all the same.
    host = FailingHost("detach")
    node = DefraNode(options_with(host))
    try:
        node.close()
        raise AssertionError("a host's failure to stop was not raised")
    except OSError:
        pass
    check(host.links.accepted(1, 1) is False, "a closed node took a link")
    try:
        node.get_p2p_info()
        raise AssertionError("the node stayed open")
    except DefraException:
        pass


def main():
    nodes_connect_over_a_link()
    refused("local links require a P2P transport", options_with(Host(), disable_p2p=True, listening_addresses=""))
    refused("max_links must be 1 to 16, got 17", options_with(Host(), max_links=17))
    a_failing_host()
    print("Test passed.")


if __name__ == "__main__":
    main()
