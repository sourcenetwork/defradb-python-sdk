# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""DefraIdentity."""


class DefraIdentity:
    """A handle to a native DefraDB identity.

    Create one with :meth:`DefraNode.identity_new`,
    :meth:`DefraNode.identity_from_private_key`,
    :meth:`DefraNode.identity_from_bearer_token` or
    :meth:`DefraNode.identity_remote`, and release it with
    :meth:`DefraNode.free_identity`.
    """

    def __init__(self, ptr: int):
        """Wraps the native identity handle ``ptr``."""
        self._ptr = ptr

    def get_pointer(self) -> int:
        """Returns the underlying native pointer."""
        return self._ptr

    def __repr__(self) -> str:
        return "DefraIdentity(0x%x)" % self._ptr
