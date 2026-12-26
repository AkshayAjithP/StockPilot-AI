"""Text and number helpers that match Rust where Python's built-ins differ."""

import math
import struct

# Rust's `str::trim` set. Python's `strip()` also removes U+001C to U+001F.
_RUST_WHITESPACE = (
    "\t\n\x0b\x0c\r \x85\xa0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


def trim(value: str) -> str:
    return value.strip(_RUST_WHITESPACE)


def to_f32(value: float) -> float:
    """Round to 32 bits, as Rust stores thresholds and vectors (0.35 -> 0.34999999...)."""
    return struct.unpack("f", struct.pack("f", value))[0]


def round_4(value: float) -> float:
    """Round to 4 decimals with halves away from zero. Python rounds halves to even."""
    scaled = value * 10000.0
    whole = math.trunc(scaled)
    if abs(scaled - whole) >= 0.5:
        whole += 1 if scaled > 0 else -1
    return whole / 10000.0
