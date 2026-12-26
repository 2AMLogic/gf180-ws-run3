# SPDX-License-Identifier: Apache-2.0
"""The shared ``ws_thw`` ctypes binding must declare what ``firmware/native/teensy_hw_sim.h`` says."""

from __future__ import annotations

import ctypes
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import ws_thw_binding as binding  # noqa: E402

HEADER = REPO_ROOT / "firmware" / "native" / "teensy_hw_sim.h"
STRUCT = re.compile(r"typedef struct \{(?P<body>.*?)\} ws_thw_callbacks;", re.DOTALL)
CALLBACK_FIELD = re.compile(
    r"^\s*(?P<ret>.+?)\s*\(\s*\*(?P<name>\w+)\s*\)\s*\((?P<params>.*)\)\s*;\s*$"
)
PLAIN_FIELD = re.compile(r"^\s*(?P<type>[^(]+?\*?)\s*(?P<name>\w+)\s*;\s*$")
FUNCTION = re.compile(
    r"^\s*(?P<ret>[\w\s]+?\*?)\s*(?P<name>ws_thw_\w+)\s*\((?P<params>.*)\)\s*;\s*$"
)

CTYPES = {
    "void": None,
    "void *": ctypes.c_void_p,
    "int": ctypes.c_int,
    "uint8_t": ctypes.c_uint8,
    "uint8_t *": ctypes.POINTER(ctypes.c_uint8),
    "uint32_t": ctypes.c_uint32,
    "size_t": ctypes.c_size_t,
    "const uint8_t *": ctypes.POINTER(ctypes.c_uint8),
    "const char *": ctypes.c_char_p,
    "ws_thw_sim *": ctypes.c_void_p,
    "const ws_thw_sim *": ctypes.c_void_p,
    "const ws_thw_callbacks *": ctypes.POINTER(binding.WsThwCallbacks),
}


def ctype(decl: str) -> object:
    """The ctypes type a C return type (``const char *``) or parameter (``uint8_t *data``) is bound to.

    ``CTYPES`` is keyed by the header's own spelling of each type, ``const`` included.
    """
    normalized = " ".join(decl.split())
    base, sep, _ = normalized.rpartition("*" if "*" in normalized else " ")
    return CTYPES[(base + sep).strip() or normalized]


def signature(ret: str, params: str) -> tuple[object, list[object]]:
    """``(restype, argtypes)`` for a C return type and a comma-separated parameter list."""
    argtypes = [ctype(p) for p in params.split(",")] if params.strip() else []
    return ctype(ret), argtypes


def declared(cfunc_type: type) -> tuple[object, list[object]]:
    """``(restype, argtypes)`` a ``CFUNCTYPE`` type declares, read off a null prototype of it."""
    prototype = cfunc_type()
    return prototype.restype, list(prototype.argtypes)


def header_callbacks() -> list[tuple[str, object, list[object] | None]]:
    """``(name, restype, argtypes)`` for each ``ws_thw_callbacks`` field in header order.

    A plain field has no ``argtypes``.
    """
    fields = []
    for line in STRUCT.search(HEADER.read_text(encoding="utf-8"))["body"].splitlines():
        callback = CALLBACK_FIELD.match(line)
        plain = PLAIN_FIELD.match(line)
        if callback:
            restype, argtypes = signature(callback["ret"], callback["params"])
            fields.append((callback["name"], restype, argtypes))
        elif plain:
            fields.append((plain["name"], ctype(plain["type"]), None))
        elif line.strip():
            raise ValueError(f"unparsed ws_thw_callbacks field: {line.strip()}")
    return fields


def header_functions() -> dict[str, tuple[object, list[object]]]:
    """``(restype, argtypes)`` for each ``ws_thw_*`` function the header declares."""
    lines = HEADER.read_text(encoding="utf-8").splitlines()
    return {m["name"]: signature(m["ret"], m["params"]) for m in map(FUNCTION.match, lines) if m}


class TestWsThwBinding(unittest.TestCase):
    def test_callbacks_follow_the_header(self) -> None:
        bound = [
            (name, *declared(c_type)) if hasattr(c_type, "argtypes") else (name, c_type, None)
            for name, c_type in binding.WsThwCallbacks._fields_
        ]
        self.assertEqual(bound, header_callbacks())

    def test_every_header_function_is_bound_with_its_signature(self) -> None:
        functions = header_functions()
        self.assertEqual(len(functions), 10, "ws_thw_* functions parsed from teensy_hw_sim.h")
        lib = binding.load_library(REPO_ROOT)
        for name, expected in functions.items():
            fn = getattr(lib, name)
            self.assertEqual((fn.restype, list(fn.argtypes or ())), expected, name)

    def test_complete_line_and_bytewise_status_replies_match(self) -> None:
        lib = binding.load_library(REPO_ROOT)
        self.assertTrue(binding.library_path(REPO_ROOT).is_file())
        sim = lib.ws_thw_new(ctypes.byref(binding.WsThwCallbacks()), 1)
        self.assertTrue(sim)
        try:
            command = b"STATUS?"
            reply = lib.ws_thw_feed(sim, command)
            self.assertIsInstance(reply, bytes)
            self.assertIn(b"pwr=off", reply)
            for byte in command:
                self.assertIsNone(lib.ws_thw_putc(sim, byte))
            self.assertEqual(lib.ws_thw_putc(sim, ord("\n")), reply)
        finally:
            lib.ws_thw_free(sim)


if __name__ == "__main__":
    unittest.main()
