"""ctypes binding of the FLake C API (include/flake.h, app/flake_capi.f90).

The shared library is looked up, in this order:

1. the path in the environment variable ``FLAKE_LIB``;
2. ``libflake.so`` / ``libflake.dylib`` / ``flake.dll`` next to this file
   (as placed by packaging, e.g. the Nix package);
3. ``ctypes.util.find_library("flake")`` (system library paths).

It is loaded on first use, so ``import flake_lake`` works without it.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
import threading

API_VERSION = 1  # FLAKE_API_VERSION in include/flake.h
NBAND_MAX = 10
NFORCING = 7
NLAKE = 8
NSTATE = 12
NDIAG = 16
NMEDIA = 3

_lock = threading.Lock()
_lib = None

if sys.platform == "darwin":
    _LIB_NAMES = ("libflake.dylib", "libflake.1.dylib")
elif sys.platform == "win32":
    _LIB_NAMES = ("flake.dll", "libflake.dll")
else:
    _LIB_NAMES = ("libflake.so", "libflake.so.1")


class LibraryNotFoundError(OSError):
    """The FLake shared library could not be found or loaded."""


def _candidates():
    env = os.environ.get("FLAKE_LIB")
    if env:
        yield env
        return  # an explicit choice must not silently fall back
    here = os.path.dirname(os.path.abspath(__file__))
    for name in _LIB_NAMES:
        path = os.path.join(here, name)
        if os.path.exists(path):
            yield path
    found = ctypes.util.find_library("flake")
    if found:
        yield found


def _declare(lib):
    c_double_p = ctypes.POINTER(ctypes.c_double)
    c_int_p = ctypes.POINTER(ctypes.c_int)

    lib.flake_api_version.restype = ctypes.c_int
    lib.flake_api_version.argtypes = []

    lib.flake_coriolis.restype = ctypes.c_double
    lib.flake_coriolis.argtypes = [ctypes.c_double]

    lib.flake_forcing.restype = ctypes.c_int
    lib.flake_forcing.argtypes = [ctypes.c_double] * 4 + [c_double_p] * 2

    lib.flake_init_state.restype = ctypes.c_int
    lib.flake_init_state.argtypes = (
        [ctypes.c_double] * 4 + [ctypes.c_int] + [ctypes.c_double] * 2 + [c_double_p]
    )

    lib.flake_step.restype = ctypes.c_int
    lib.flake_step.argtypes = [
        c_double_p,  # forcing[NFORCING]
        c_double_p,  # lake[NLAKE]
        ctypes.c_int,  # sediments
        c_int_p,  # nband[NMEDIA]
        c_double_p,  # frac[NMEDIA][NBAND_MAX]
        c_double_p,  # extincoef[NMEDIA][NBAND_MAX]
        c_double_p,  # state_in[NSTATE]
        c_double_p,  # state_out[NSTATE]
        c_double_p,  # diag[NDIAG]
    ]


def load():
    """Return the loaded library (a ``ctypes.CDLL``), loading it if needed."""
    global _lib
    with _lock:
        if _lib is not None:
            return _lib
        errors = []
        for path in _candidates():
            try:
                lib = ctypes.CDLL(path)
                _declare(lib)
            except (OSError, AttributeError) as exc:
                errors.append("%s: %s" % (path, exc))
                continue
            version = lib.flake_api_version()
            if version != API_VERSION:
                errors.append(
                    "%s: API version %d, expected %d" % (path, version, API_VERSION)
                )
                continue
            _lib = lib
            return lib
        detail = "; ".join(errors) if errors else "no candidate found"
        raise LibraryNotFoundError(
            "cannot load the FLake shared library (%s). Build it with CMake "
            "(target flake_shared, option FLAKE_BUILD_SHARED) and set FLAKE_LIB "
            "to the path of libflake." % detail
        )
