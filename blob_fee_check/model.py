"""Load and validate a chainspec and header files. Every problem raises InputError (exit 2). Integers only."""
import json
from typing import Any, Dict, List, Optional, Tuple

MAX_BYTES = 1000000
MAX_VALUE = 2 ** 63 - 1
FORKS = ("cancun", "prague", "osaka", "bpo1", "bpo2", "bpo3", "bpo4", "bpo5")
HEADER_KEYS = ("number", "timestamp", "gas_limit", "gas_used", "base_fee_per_gas", "blob_gas_used", "excess_blob_gas",
               "stated_blob_base_fee")


class InputError(Exception):
    pass


class Schedule:
    def __init__(self, target: int, maximum: int, fraction: int) -> None:
        self.target = target
        self.max = maximum
        self.fraction = fraction


class Chainspec:
    def __init__(self) -> None:
        self.times: Dict[str, int] = {}
        self.entries: Dict[str, Schedule] = {}
        self.reserve_from: Optional[str] = None
        self.policy = "inherit"


class Header:
    def __init__(self, values: Dict[str, Any]) -> None:
        self.number: int = values["number"]
        self.timestamp: int = values["timestamp"]
        self.gas_limit: int = values["gas_limit"]
        self.gas_used: int = values["gas_used"]
        self.base_fee: int = values["base_fee_per_gas"]
        self.blob_used: int = values["blob_gas_used"]
        self.excess: int = values["excess_blob_gas"]
        self.stated_fee: Optional[int] = values["stated_blob_base_fee"]


def _obj(v: Any, keys: Tuple[str, ...], where: str) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise InputError("%s must be an object" % where)
    for k in keys:
        if k not in v:
            raise InputError("%s is missing key %s" % (where, k))
    for k in v:
        if k not in keys:
            raise InputError("%s has unknown key %s" % (where, ascii(k)))
    return v


def _int(v: Any, where: str, low: int = 0) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise InputError("%s must be an integer" % where)
    if v < low or v > MAX_VALUE:
        raise InputError("%s must be from %d to %d" % (where, low, MAX_VALUE))
    return v


def _fork(v: Any, where: str) -> str:
    if not isinstance(v, str) or v not in FORKS:
        raise InputError("%s is not a known fork name (%s)" % (where, ", ".join(FORKS)))
    return v


def load_chainspec(data: Any) -> Chainspec:
    d = _obj(data, ("forks", "blobSchedule", "reserve_price_from", "policy"), "chainspec")
    c = Chainspec()
    forks = d["forks"]
    if not isinstance(forks, dict):
        raise InputError("forks must be an object")
    for name, t in forks.items():
        c.times[_fork(name, "forks key %s" % ascii(name))] = _int(t, "forks.%s" % name)
    last = -1
    for name in FORKS:
        if name in c.times:
            if c.times[name] < last:
                raise InputError("fork times must not decrease in fork order (%s)" % name)
            last = c.times[name]
    sched = d["blobSchedule"]
    if not isinstance(sched, dict):
        raise InputError("blobSchedule must be an object")
    for name, e in sched.items():
        eo = _obj(e, ("target", "max", "baseFeeUpdateFraction"), "blobSchedule.%s" % name)
        c.entries[_fork(name, "blobSchedule key %s" % ascii(name))] = Schedule(
            _int(eo["target"], "blobSchedule.%s.target" % name, 1), _int(eo["max"], "blobSchedule.%s.max" % name, 1),
            _int(eo["baseFeeUpdateFraction"], "blobSchedule.%s.baseFeeUpdateFraction" % name, 1))
        if c.entries[name].max <= c.entries[name].target:
            raise InputError("blobSchedule.%s.max must be above target" % name)
    if d["reserve_price_from"] is not None:
        c.reserve_from = _fork(d["reserve_price_from"], "reserve_price_from")
    pol = _obj(d["policy"], ("missing_schedule_entry",), "policy")
    if pol["missing_schedule_entry"] not in ("inherit", "error"):
        raise InputError("policy.missing_schedule_entry must be one of inherit, error")
    c.policy = pol["missing_schedule_entry"]
    seen_entry = False
    for name in FORKS:
        if name in c.entries:
            seen_entry = True
        if name not in c.times:
            continue
        if name not in c.entries and (c.policy == "error" or not seen_entry):
            raise InputError("no blob schedule entry for fork %s%s" % (name, "" if c.policy == "error" else " and nothing earlier to inherit"))
    return c


def load_headers(data: Any) -> List[Header]:
    if not isinstance(data, list) or not 1 <= len(data) <= 2000:
        raise InputError("headers must be a list of 1 to 2000 headers")
    out: List[Header] = []
    for i, h in enumerate(data):
        where = "headers[%d]" % i
        o = _obj(h, HEADER_KEYS, where)
        for k in HEADER_KEYS:
            if k == "stated_blob_base_fee" and o[k] is None:
                continue
            _int(o[k], "%s.%s" % (where, k), 2 if k == "gas_limit" else 0)
        hd = Header(o)
        if out and hd.number != out[-1].number + 1:
            raise InputError("%s.number must be the previous number plus 1" % where)
        if out and hd.timestamp < out[-1].timestamp:
            raise InputError("%s.timestamp goes backwards" % where)
        out.append(hd)
    return out


def read_json(path: str) -> Any:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("cannot read file")
    if len(raw) > MAX_BYTES:
        raise InputError("larger than %d bytes" % MAX_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    try:
        return json.loads(text, parse_float=_no_float, parse_constant=_no_float)
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; every field is an integer")
