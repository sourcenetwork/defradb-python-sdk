# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Loads libdefradb and binds the C API that _capi declares.

The Java SDK reaches DefraDB through a JNI wrapper; Python calls the C API
directly through ctypes. This module holds what the wrapper's helpers do:
string conversion, results, and the buffers a call owns.
"""

from __future__ import annotations

import codecs
import ctypes
import os
import sys
import threading
from typing import Optional

from . import _capi

_LIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_lib")


class _Api:
    """The C API's functions, each bound with the types _capi declares. A
    function the library does not export (the profiling calls, without
    DefraDB's ``profiling`` feature) is absent."""


C = _Api()
_lock = threading.Lock()
_loaded = False


def _library_name() -> str:
    if sys.platform == "darwin":
        return "libdefradb.dylib"
    if sys.platform == "win32":
        return "defradb.dll"
    return "libdefradb.so"


def load() -> _Api:
    """Loads the library once and binds its functions."""
    global _loaded
    if _loaded:
        return C
    with _lock:
        if _loaded:
            return C
        path = os.path.join(_LIB_DIR, _library_name())
        if not os.path.exists(path):
            raise ImportError(
                "the DefraDB native library is missing: expected %s. Build the SDK "
                "with build.sh, or install a wheel built for this platform." % path
            )
        lib = ctypes.CDLL(path)
        for name, (restype, argtypes) in _capi.FUNCTIONS.items():
            try:
                fn = getattr(lib, name)
            except AttributeError:
                continue
            fn.restype = restype
            fn.argtypes = argtypes
            setattr(C, name, fn)
        C.library = lib
        C.path = path
        _loaded = True
    return C


# -----------------------------------------------------------------------------
# Strings
# -----------------------------------------------------------------------------


def _surrogates(error):
    """An encode error handler: a surrogate pair becomes its code point, and
    an unpaired surrogate, which has no UTF-8 form and which DefraDB would
    refuse with the whole string, becomes U+FFFD, as the Java SDK does."""
    if not isinstance(error, UnicodeEncodeError):
        raise error
    text = error.object[error.start:error.end]
    out = []
    i = 0
    while i < len(text):
        high = ord(text[i])
        if 0xD800 <= high <= 0xDBFF and i + 1 < len(text) and 0xDC00 <= ord(text[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((high - 0xD800) << 10) + (ord(text[i + 1]) - 0xDC00)))
            i += 2
        elif 0xD800 <= high <= 0xDFFF:
            out.append("�")
            i += 1
        else:
            out.append(text[i])
            i += 1
    # The UTF-8 encoder takes a replacement as bytes, or as ASCII text only.
    return "".join(out).encode("utf-8"), error.end


codecs.register_error("defradb.surrogates", _surrogates)


def utf8(s: Optional[str]) -> Optional[bytes]:
    """``s`` as the NUL-terminated UTF-8 a ``const char *`` takes; None for None."""
    if s is None:
        return None
    if not isinstance(s, str):
        raise TypeError("expected a str, got %s" % type(s).__name__)
    return s.encode("utf-8", "defradb.surrogates")


def text(b: Optional[bytes]) -> Optional[str]:
    """A C string from DefraDB as a str; malformed UTF-8 becomes U+FFFD."""
    if b is None:
        return None
    return b.decode("utf-8", "replace")


# -----------------------------------------------------------------------------
# Results
# -----------------------------------------------------------------------------


class DefraResult:
    """A DefraDB call's outcome: status 0 is success, 1 an error (in
    ``error``), 2 a started subscription (its ID in ``value``)."""

    __slots__ = ("status", "error", "value")

    def __init__(self, status: int, error: Optional[str], value: Optional[str]):
        self.status = status
        self.error = error
        self.value = value


class DefraHandleResult:
    """A call that makes a node, identity or transaction: its status, error
    and handle."""

    __slots__ = ("status", "error", "handle")

    def __init__(self, status: int, error: Optional[str], handle: int):
        self.status = status
        self.error = error
        self.handle = handle


def result(res) -> DefraResult:
    """``res`` converted, and freed with the C API's own free function."""
    try:
        return DefraResult(res.status, text(res.error), text(res.value))
    finally:
        C.defra_result_free(ctypes.byref(res))


def refused(message: str) -> DefraResult:
    """The result of a call the SDK refuses before reaching DefraDB."""
    return DefraResult(1, message, "")


def handle_result(res, handle_field: str, free) -> DefraHandleResult:
    try:
        return DefraHandleResult(res.status, text(res.error), getattr(res, handle_field))
    finally:
        free(ctypes.byref(res))


def sized(fn, *args):
    """Calls a ``_sized`` function: its last argument is the options struct,
    passed by pointer with its size, so a newer library reads exactly the
    fields this SDK knows."""
    opts = args[-1]
    return fn(*args[:-1], ctypes.byref(opts), ctypes.sizeof(opts))


# -----------------------------------------------------------------------------
# Buffers a call owns
# -----------------------------------------------------------------------------


class Buffers:
    """The byte buffers one call hands DefraDB, kept alive until it returns.
    A buffer holding key material is wiped when the call ends."""

    def __init__(self) -> None:
        self._secrets = []
        self._kept = []

    def bytes_of(self, data, secret: bool = False):
        """``data`` copied into a buffer the call owns: a pointer and its
        length; (None, 0) for None or empty."""
        if data is None or len(data) == 0:
            return None, 0
        data = bytes(data)
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        if secret:
            self._secrets.append(buf)
        else:
            self._kept.append(buf)
        return ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)), len(data)

    def secret_text(self, s: Optional[str]):
        """``s`` as a C string in a buffer wiped when the call ends, for key
        material; None for None."""
        b = utf8(s)
        if b is None:
            return None
        buf = ctypes.create_string_buffer(b)
        self._secrets.append(buf)
        return ctypes.cast(buf, ctypes.c_char_p)

    def close(self) -> None:
        for buf in self._secrets:
            ctypes.memset(buf, 0, ctypes.sizeof(buf))
        self._secrets.clear()
        self._kept.clear()

    def __enter__(self) -> "Buffers":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
