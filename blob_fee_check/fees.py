"""Exact integer fee maths: EIP-1559, EIP-4844 (fake_exponential), EIP-7691, EIP-7840 and EIP-7918."""
from typing import Optional, Tuple

from .model import FORKS, Chainspec, Header, InputError, Schedule

GAS_PER_BLOB = 131072
BLOB_BASE_COST = 8192
MAX_EXPONENT = 2000
MIN_GAS_LIMIT = 5000


def fake_exponential(factor: int, numerator: int, denominator: int) -> int:
    if numerator > MAX_EXPONENT * denominator:
        raise InputError("numbers are too large to recompute")
    i = 1
    output = 0
    accum = factor * denominator
    while accum > 0:
        output += accum
        accum = accum * numerator // (denominator * i)
        i += 1
    return output // denominator


def active_fork(spec: Chainspec, timestamp: int) -> Optional[str]:
    found: Optional[str] = None
    for name in FORKS:
        if name in spec.times and timestamp >= spec.times[name]:
            found = name
    return found


def schedule_for(spec: Chainspec, fork: str) -> Schedule:
    """The fork's own entry, else the nearest earlier entry (policy inherit)."""
    for name in reversed(FORKS[:FORKS.index(fork) + 1]):
        if name in spec.entries:
            return spec.entries[name]
    raise InputError("no blob schedule entry for fork %s" % fork)


def previous_fork(spec: Chainspec, fork: str) -> Optional[str]:
    before = [n for n in FORKS[:FORKS.index(fork)] if n in spec.times]
    return before[-1] if before else None


def next_base_fee(parent: Header) -> int:
    target = parent.gas_limit // 2
    base = parent.base_fee
    if parent.gas_used == target:
        return base
    if parent.gas_used > target:
        return base + max(base * (parent.gas_used - target) // target // 8, 1)
    return base - base * (target - parent.gas_used) // target // 8


def gas_limit_ok(parent_limit: int, limit: int) -> bool:
    room = parent_limit // 1024
    return abs(limit - parent_limit) < room and limit >= MIN_GAS_LIMIT


def reserve_active(spec: Chainspec, fork: str) -> bool:
    if spec.reserve_from is None or spec.reserve_from not in spec.times:
        return False
    return FORKS.index(fork) >= FORKS.index(spec.reserve_from)


def expected_excess(spec: Chainspec, parent: Optional[Header], parent_in_blob_era: bool, fork: str) -> Tuple[int, str, int]:
    """Return (excess, branch, pre-7918 excess) for a child block of the given fork."""
    sched = schedule_for(spec, fork)
    pexcess = parent.excess if parent is not None and parent_in_blob_era else 0
    pused = parent.blob_used if parent is not None and parent_in_blob_era else 0
    target_gas = sched.target * GAS_PER_BLOB
    normal = pexcess + pused - target_gas
    if pexcess + pused < target_gas:
        return 0, "zero", 0
    if parent is not None and reserve_active(spec, fork):
        if BLOB_BASE_COST * parent.base_fee > GAS_PER_BLOB * fake_exponential(1, pexcess, sched.fraction):
            return pexcess + pused * (sched.max - sched.target) // sched.max, "reserve", normal
    return normal, "normal", normal
