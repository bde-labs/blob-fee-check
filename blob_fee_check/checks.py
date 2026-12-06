"""The four checks over one header file, given a chainspec."""
from typing import List, Optional

from .fees import (GAS_PER_BLOB, MAX_EXPONENT, MIN_GAS_LIMIT, active_fork, expected_excess, fake_exponential,
                   gas_limit_ok, next_base_fee, previous_fork, schedule_for)
from .model import FORKS, Chainspec, Header


class Finding:
    def __init__(self, subject: str, check: str, severity: str, message: str) -> None:
        self.subject = subject
        self.check = check
        self.severity = severity
        self.message = message

    def line(self, file: str) -> str:
        return "%s: %s %s %s: %s" % (file, self.subject, self.check, self.severity, self.message)


def chainspec_findings(spec: Chainspec) -> List[Finding]:
    out: List[Finding] = []
    for name in FORKS:
        if name in spec.entries and name not in spec.times:
            out.append(Finding("chainspec", "fork-schedule", "warn", "blobSchedule has an entry for %s but forks has no activation time for it" % name))
    return out


def header_findings(spec: Chainspec, headers: List[Header]) -> List[Finding]:
    out: List[Finding] = []
    forks = [active_fork(spec, h.timestamp) for h in headers]
    for i, h in enumerate(headers):
        sub = "#%d" % h.number
        fork = forks[i]
        parent = headers[i - 1] if i > 0 else None
        pfork = forks[i - 1] if i > 0 else None
        if fork is not None and pfork is not None and fork != pfork:
            old, new = schedule_for(spec, pfork), schedule_for(spec, fork)
            out.append(Finding(sub, "fork-schedule", "info", "fork boundary %s to %s: target %d to %d, max %d to %d, fraction %d to %d" % (pfork, fork, old.target, new.target, old.max, new.max, old.fraction, new.fraction)))
        if h.gas_used > h.gas_limit:
            out.append(Finding(sub, "base-fee", "error", "gas_used %d is above gas_limit %d" % (h.gas_used, h.gas_limit)))
        if parent is None:
            if h.gas_limit < MIN_GAS_LIMIT:
                out.append(Finding(sub, "base-fee", "error", "gas limit %d is below minimum %d" % (h.gas_limit, MIN_GAS_LIMIT)))
        else:
            want = next_base_fee(parent)
            if h.base_fee != want:
                out.append(Finding(sub, "base-fee", "error", "stated base fee %d, expected %d (parent base fee %d, gas used %d of target %d)" % (h.base_fee, want, parent.base_fee, parent.gas_used, parent.gas_limit // 2)))
            if not gas_limit_ok(parent.gas_limit, h.gas_limit):
                out.append(Finding(sub, "base-fee", "error", "gas limit %d is not within parent %d plus or minus %d (exclusive) and at least %d" % (h.gas_limit, parent.gas_limit, parent.gas_limit // 1024, MIN_GAS_LIMIT)))
        if fork is None:
            continue
        sched = schedule_for(spec, fork)
        if h.blob_used % GAS_PER_BLOB != 0 or h.blob_used > sched.max * GAS_PER_BLOB:
            out.append(Finding(sub, "excess-blob-gas", "error", "blob_gas_used %d must be a multiple of %d and at most %d (max %d blobs for %s)" % (h.blob_used, GAS_PER_BLOB, sched.max * GAS_PER_BLOB, sched.max, fork)))
        if parent is not None:
            want_excess, branch, pre = expected_excess(spec, parent, pfork is not None, fork)
            out.append(Finding(sub, "excess-blob-gas", "info", "branch %s" % branch))
            if h.excess != want_excess:
                out.append(Finding(sub, "excess-blob-gas", "error", "stated excess_blob_gas %d, expected %d (branch %s)" % (h.excess, want_excess, branch)))
                if h.excess == pre and pre != want_excess:
                    out.append(Finding(sub, "blob-base-fee", "warn", "pre-7918: the stated excess equals the formula without the reserve price"))
        fee = fake_exponential(1, h.excess, sched.fraction)
        if h.stated_fee is not None and h.stated_fee != fee:
            out.append(Finding(sub, "blob-base-fee", "error", "stated blob base fee %d, expected %d (excess %d, fraction %d)" % (h.stated_fee, fee, h.excess, sched.fraction)))
            before = previous_fork(spec, fork)
            if before is not None:
                old_fraction = schedule_for(spec, before).fraction
                if h.excess <= MAX_EXPONENT * old_fraction:
                    old_fee = fake_exponential(1, h.excess, old_fraction)
                    if h.stated_fee == old_fee:
                        out.append(Finding(sub, "blob-base-fee", "warn", "previous-fork fraction: the stated fee equals the result with the %s fraction" % before))
    return out
