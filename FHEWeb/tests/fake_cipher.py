"""Writes a small file with the same layout as a serialized CKKS ciphertext: two polynomials, each a list of limbs.
Each limb is a 64-bit length (65536) and 65536 64-bit coefficients; the first limb of a polynomial is 56 bits wide."""
import os
import struct
import sys

N = 65536


def limb(bits):
    top = 1 << (bits - 1)
    raw = os.urandom(N * 8)
    words = [(int.from_bytes(raw[i:i + 8], "little") & ((1 << bits) - 1)) | 1 for i in range(0, N * 8, 8)]
    words[0] |= top
    return struct.pack("<Q", N) + struct.pack(f"<{N}Q", *words)


path, limbs = sys.argv[1], int(sys.argv[2])
with open(path, "wb") as out:
    out.write(b"\x01\x00\x00\x00fake-header" * 5)
    for _ in range(2):
        for index in range(limbs):
            out.write(limb(56 if index == 0 else 52))
            out.write(b"\x00" * 12)
