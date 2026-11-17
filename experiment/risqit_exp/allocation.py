"""Integer quotas by the largest-remainder method, with a deterministic tie-break."""

from __future__ import annotations

import math
from collections.abc import Mapping


def largest_remainder(total: int, weights: Mapping[str, float]) -> dict[str, int]:
    """Split `total` into integers proportional to `weights`.

    Each key first gets floor(share); the leftover units go to the largest fractional
    remainders. Ties are broken by the insertion order of `weights` (earlier wins), so the
    result never depends on hashing or floating-point noise in sorting.
    """
    if total < 0:
        raise ValueError("total must be non-negative")
    weight_sum = float(sum(weights.values()))
    if weight_sum <= 0:
        raise ValueError("weights must have a positive sum")
    keys = list(weights)
    exact = {k: total * weights[k] / weight_sum for k in keys}
    quotas = {k: math.floor(exact[k]) for k in keys}
    leftover = total - sum(quotas.values())
    order = sorted(keys, key=lambda k: (-(exact[k] - quotas[k]), keys.index(k)))
    for k in order[:leftover]:
        quotas[k] += 1
    return quotas
