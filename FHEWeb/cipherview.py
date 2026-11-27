"""Reads the real structure of a serialized OpenFHE CKKS ciphertext and draws it.

A ciphertext is two polynomials c0 and c1. Each has N = 65536 coefficients, stored once per RNS limb (one prime each).
The file holds, for every limb, a 64-bit length (65536) followed by 65536 64-bit coefficients. The first limb uses the
56-bit first modulus and the others 52-bit primes, so a limb can be told apart by its length prefix and its bit width.
Nothing here modifies a ciphertext or calls the FHE binaries. The numbers are shown as stored; nothing is drawn.
"""

import re
import struct

import numpy as np

N = 65536
LENGTH = struct.pack("<Q", N)
FIRST_MODULUS_BITS = 56          # generate_context(16, 56, 52, ...)
MIN_LIMB_BITS = 50


class NotACiphertext(ValueError):
    pass


def find_limbs(data):
    """Offsets of every coefficient array: [(offset of first coefficient, bit width), ...] in file order."""
    limbs = []
    for match in re.finditer(re.escape(LENGTH), data):
        start = match.start() + 8
        end = start + N * 8
        if end > len(data):
            continue
        values = np.frombuffer(data, dtype="<u8", count=N, offset=start)
        bits = int(values.max()).bit_length()
        if bits in (52, 53, 54, 55, 56) and int(np.count_nonzero(values)) > N // 2:
            limbs.append((start, bits))
    return limbs


def split_polynomials(limbs):
    """c0 starts at the first 56-bit limb and c1 at the next one."""
    starts = [i for i, (_, bits) in enumerate(limbs) if bits == FIRST_MODULUS_BITS]
    if len(starts) != 2 or starts[0] != 0:
        raise NotACiphertext("không nhận ra cấu trúc hai đa thức của bản mã")
    c0, c1 = limbs[starts[0]:starts[1]], limbs[starts[1]:]
    if len(c0) != len(c1):
        raise NotACiphertext("hai đa thức có số lớp khác nhau")
    return c0, c1


def load(path):
    with open(path, "rb") as handle:
        data = handle.read()
    c0, c1 = split_polynomials(find_limbs(data))
    return data, [c0, c1]


def limb_values(data, limb):
    return np.frombuffer(data, dtype="<u8", count=N, offset=limb[0])


def describe(path):
    """Numbers that are read straight from the file."""
    data, polys = load(path)
    flat = [limb for poly in polys for limb in poly]
    return {"polynomials": 2, "limbs": len(polys[0]), "coefficients_per_limb": N,
            "coefficients_total": 2 * len(polys[0]) * N, "bytes": len(data),
            "coefficient_bytes": 2 * len(polys[0]) * N * 8, "limb_bits": [bits for _, bits in polys[0]],
            "other_bytes": len(data) - 2 * len(polys[0]) * N * 8, "first_offset": flat[0][0]}


def compare(path_a, path_b):
    """Two encryptions of the same image: how many coefficients agree and how strongly they correlate."""
    data_a, polys_a = load(path_a)
    data_b, polys_b = load(path_b)
    equal = total = 0
    correlations = []
    for poly_a, poly_b in zip(polys_a, polys_b):
        for limb_a, limb_b in zip(poly_a, poly_b):
            a, b = limb_values(data_a, limb_a), limb_values(data_b, limb_b)
            equal += int(np.count_nonzero(a == b))
            total += N
            correlations.append(float(np.corrcoef(a.astype(np.float64), b.astype(np.float64))[0, 1]))
    return {"equal": equal, "total": total, "max_abs_correlation": round(max(abs(c) for c in correlations), 4)}


def sample(path, count=6):
    """The first coefficients of the first limb of c0 and of c1, exactly as stored (64-bit integers)."""
    data, polys = load(path)
    rows = []
    for name, poly in (("c0", polys[0]), ("c1", polys[1])):
        values = limb_values(data, poly[0])[:count]
        rows.append({"poly": name, "limb": 0, "bits": poly[0][1], "values": [int(v) for v in values]})
    return rows
