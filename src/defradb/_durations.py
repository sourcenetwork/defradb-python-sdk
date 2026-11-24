# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Timeouts as the C API takes them: whole milliseconds, 0 for none."""

import warnings
from decimal import Decimal, InvalidOperation

from .exceptions import DefraException

_INT64_MAX = 2**63 - 1
_UNIT_NANOS = {
    "ns": 1,
    "us": 1_000,
    "µs": 1_000,
    "μs": 1_000,
    "ms": 1_000_000,
    "s": 1_000_000_000,
    "m": 60_000_000_000,
    "h": 3_600_000_000_000,
}


def millis(timeout_millis: int) -> int:
    """``timeout_millis``, checked: zero is no timeout, and it must not be negative."""
    if isinstance(timeout_millis, bool) or not isinstance(timeout_millis, int):
        raise TypeError("timeout must be an int of milliseconds, got %r" % (timeout_millis,))
    if timeout_millis < 0:
        raise ValueError("timeout must not be negative: %dms" % timeout_millis)
    return min(timeout_millis, _INT64_MAX)


def go_millis(timeout) -> int:
    """A Go duration string ("1m30s", "250ms", "1.5h") in milliseconds; None
    or empty is no timeout. A positive duration under a millisecond is one
    millisecond, since 0 would mean none."""
    if not timeout:
        return 0
    s = timeout[1:] if timeout.startswith("+") else timeout
    if s == "0":
        return 0
    if not s or s.startswith("-"):
        raise _invalid()
    nanos = Decimal(0)
    i = 0
    while i < len(s):
        start = i
        while i < len(s) and (s[i].isdigit() or s[i] == "."):
            i += 1
        try:
            value = Decimal(s[start:i])
        except InvalidOperation:
            raise _invalid() from None
        unit_start = i
        while i < len(s) and not s[i].isdigit() and s[i] != ".":
            i += 1
        unit = _UNIT_NANOS.get(s[unit_start:i])
        if unit is None:
            raise _invalid()
        nanos += value * unit
    if nanos == 0:
        return 0
    ms = int(nanos // 1_000_000)
    if ms >= _INT64_MAX:
        return _INT64_MAX
    return max(1, ms)


def timeout(value) -> int:
    """A sync call's timeout: milliseconds, or a deprecated Go duration string."""
    if isinstance(value, str):
        warnings.warn(
            "a Go duration string timeout is deprecated: pass milliseconds as an int",
            DeprecationWarning,
            stacklevel=3,
        )
        return go_millis(value)
    return millis(value)


def _invalid() -> DefraException:
    return DefraException('invalid timeout: expected a duration such as "30s" or "1m30s"')
