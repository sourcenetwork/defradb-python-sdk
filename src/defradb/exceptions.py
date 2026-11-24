# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""The SDK's exceptions."""


class DefraException(Exception):
    """Raised when a DefraDB operation fails; its message is DefraDB's error."""


class DefraSignRetryableException(Exception):
    """Raised by a :class:`DefraRemoteSigner` whose request did not reach its
    signer, or whose answer did not come back.

    Signing the same bytes again is safe, so DefraDB may ask again. Any other
    exception from a signer fails the signature.
    """
