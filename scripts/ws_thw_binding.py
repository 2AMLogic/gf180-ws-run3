# SPDX-License-Identifier: Apache-2.0
"""ctypes binding of the pin-level Teensy hardware bridge, ``libwsboard_teensy_hw.so``.

Everything here mirrors ``firmware/native/teensy_hw_sim.h``: ``WsThwCallbacks`` is
``ws_thw_callbacks`` field for field, the ``ON_*`` types are its named callbacks, and
``load_library`` binds every ``ws_thw_*`` function the header declares.
``tests/test_ws_thw_binding.py`` compares this module with the header, so a layout edit
shows up there rather than at a caller.

``audit_board_prefab_safety.py`` and ``run_digital_twin_hil.py`` both load the bridge
through this module; each keeps its own callback instances and native handle.
"""

from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

_U8P = ctypes.POINTER(ctypes.c_uint8)

ON_PIN_CHANGE = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint32
)
ON_PIN_READ = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
ON_ADC_READ_RAW = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
ON_I2C_WRITE = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, _U8P, ctypes.c_size_t, ctypes.c_int
)
ON_I2C_READ = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, _U8P, ctypes.c_size_t
)
ON_FREQ_COUNT = ctypes.CFUNCTYPE(
    ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
)
ON_DELAY_US = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32)


class WsThwCallbacks(ctypes.Structure):
    """``ws_thw_callbacks``; the fields follow the header's order."""

    _fields_ = [
        ("ctx", ctypes.c_void_p),
        ("on_pin_change", ON_PIN_CHANGE),
        ("on_pin_read", ON_PIN_READ),
        ("on_adc_read_raw", ON_ADC_READ_RAW),
        ("on_i2c_write", ON_I2C_WRITE),
        ("on_i2c_read", ON_I2C_READ),
        ("on_freq_count", ON_FREQ_COUNT),
        ("on_delay_us", ON_DELAY_US),
    ]


def library_path(repo_root: Path) -> Path:
    """Where ``make -C firmware native`` puts the bridge under ``repo_root``."""
    return repo_root / "firmware/build/native/libwsboard_teensy_hw.so"


def load_library(repo_root: Path) -> ctypes.CDLL:
    """Load the bridge under ``repo_root``, building it first if it is absent, and bind its ABI."""
    lib_path = library_path(repo_root)
    if not lib_path.exists():
        subprocess.run(["make", "-C", str(repo_root / "firmware"), "native"], check=True)
    lib = ctypes.CDLL(str(lib_path))
    lib.ws_thw_new.argtypes = [ctypes.POINTER(WsThwCallbacks), ctypes.c_int]
    lib.ws_thw_new.restype = ctypes.c_void_p
    lib.ws_thw_free.argtypes = [ctypes.c_void_p]
    lib.ws_thw_free.restype = None
    lib.ws_thw_link.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_link.restype = None
    lib.ws_thw_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.ws_thw_feed.restype = ctypes.c_char_p
    lib.ws_thw_putc.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_putc.restype = ctypes.c_char_p
    lib.ws_thw_pin_mode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_pin_mode.restype = ctypes.c_int
    lib.ws_thw_pin_out.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_pin_out.restype = ctypes.c_int
    lib.ws_thw_pin_pwm_hz.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_pin_pwm_hz.restype = ctypes.c_uint32
    lib.ws_thw_last_spi_mode.argtypes = [ctypes.c_void_p]
    lib.ws_thw_last_spi_mode.restype = ctypes.c_uint8
    lib.ws_thw_last_spi_bit_order.argtypes = [ctypes.c_void_p]
    lib.ws_thw_last_spi_bit_order.restype = ctypes.c_uint8
    return lib
