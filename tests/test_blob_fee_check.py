import contextlib
import copy
import io
import os
import unittest
from typing import Any, Dict, List, Optional

from blob_fee_check import cli
from blob_fee_check.checks import chainspec_findings, header_findings
from blob_fee_check.fees import expected_excess, fake_exponential, gas_limit_ok, next_base_fee, schedule_for
from blob_fee_check.model import Header, InputError, load_chainspec, load_headers, read_json

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
GWEI = 1000000000
TIMES = {"cancun": 1710338135, "prague": 1746612311, "osaka": 1764798551, "bpo1": 1765290071, "bpo2": 1767747671}
SCHEDULE = {"cancun": {"target": 3, "max": 6, "baseFeeUpdateFraction": 3338477},
            "prague": {"target": 6, "max": 9, "baseFeeUpdateFraction": 5007716},
            "bpo1": {"target": 10, "max": 15, "baseFeeUpdateFraction": 8346193},
            "bpo2": {"target": 14, "max": 21, "baseFeeUpdateFraction": 11684671}}
BPO2_TIME = 1767747683


def spec_data(policy: str = "inherit", reserve: Optional[str] = "osaka") -> Dict[str, Any]:
    return {"forks": dict(TIMES), "blobSchedule": copy.deepcopy(SCHEDULE), "reserve_price_from": reserve,
            "policy": {"missing_schedule_entry": policy}}


def header(number: int = 1, timestamp: int = BPO2_TIME, gas_limit: int = 60000000, gas_used: int = 30000000,
           base_fee: int = GWEI, blob_used: int = 0, excess: int = 0, fee: Optional[int] = None) -> Dict[str, Any]:
    return {"number": number, "timestamp": timestamp, "gas_limit": gas_limit, "gas_used": gas_used,
            "base_fee_per_gas": base_fee, "blob_gas_used": blob_used, "excess_blob_gas": excess, "stated_blob_base_fee": fee}


def pair(parent: Dict[str, Any], child: Dict[str, Any]) -> List[Dict[str, Any]]:
    parent = dict(parent, number=1)
    return [parent, dict(child, number=2)]


def texts(data: List[Dict[str, Any]], check: str, severity: str) -> List[str]:
    found = header_findings(load_chainspec(spec_data()), load_headers(data))
    return [f.message for f in found if f.check == check and f.severity == severity]


def run_cli(args: List[str]) -> List[Any]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    return [code, out.getvalue(), err.getvalue()]


class BlobFeeCheckTests(unittest.TestCase):
    def test_fake_exponential_vectors(self) -> None:
        fractions = [3338477, 5007716, 8346193, 11684671]
        self.assertEqual([fake_exponential(1, 100000000, f) for f in fractions], [10203769476395, 470442149, 159773, 5209])
        self.assertEqual([fake_exponential(1, 0, f) for f in fractions], [1, 1, 1, 1])
        with self.assertRaises(InputError):
            fake_exponential(1, 10 ** 12, 1)

    def test_base_fee_up_down_and_floor(self) -> None:
        def nxt(base: int, used: int) -> int:
            return next_base_fee(Header(header(base_fee=base, gas_used=used)))
        self.assertEqual(nxt(GWEI, 60000000), 1125000000)
        self.assertEqual(nxt(GWEI, 0), 875000000)
        self.assertEqual(nxt(GWEI, 30000000), GWEI)
        self.assertEqual(nxt(7, 30000001), 8)
        self.assertEqual(nxt(7, 0), 7)
        self.assertEqual(nxt(9, 0), 8)

    def test_gas_limit_bounds(self) -> None:
        room = 30000000 // 1024
        self.assertTrue(gas_limit_ok(30000000, 30000000 + room - 1))
        self.assertTrue(gas_limit_ok(30000000, 30000000 - room + 1))
        self.assertFalse(gas_limit_ok(30000000, 30000000 + room))
        self.assertFalse(gas_limit_ok(30000000, 30000000 - room))
        self.assertFalse(gas_limit_ok(5100, 4999))
        data = pair(header(gas_limit=30000000, gas_used=15000000), header(gas_limit=30000000 + room, base_fee=GWEI))
        self.assertEqual(len(texts(data, "base-fee", "error")), 1)

    def test_first_header_standalone_gas_checks(self) -> None:
        over = [header(gas_limit=60000000, gas_used=60000001)]
        self.assertEqual(texts(over, "base-fee", "error"), ["gas_used 60000001 is above gas_limit 60000000"])
        low = [header(gas_limit=4999, gas_used=0)]
        self.assertEqual(texts(low, "base-fee", "error"), ["gas limit 4999 is below minimum 5000"])
        both = [header(gas_limit=4999, gas_used=5000)]
        self.assertEqual(len(texts(both, "base-fee", "error")), 2)
        ok = [header(gas_limit=5000, gas_used=5000)]
        self.assertEqual(texts(ok, "base-fee", "error"), [])

    def test_first_activated_fork_inherits_earlier_schedule(self) -> None:
        raw = {
            "forks": {"prague": TIMES["prague"]},
            "blobSchedule": {"cancun": dict(SCHEDULE["cancun"])},
            "reserve_price_from": None,
            "policy": {"missing_schedule_entry": "inherit"},
        }
        spec = load_chainspec(raw)
        sched = schedule_for(spec, "prague")
        self.assertEqual((sched.target, sched.max, sched.fraction), (3, 6, 3338477))
        self.assertEqual(
            [f.message for f in chainspec_findings(spec)],
            ["blobSchedule has an entry for cancun but forks has no activation time for it"],
        )
        later_only = copy.deepcopy(raw)
        later_only["blobSchedule"] = {"osaka": dict(SCHEDULE["prague"])}
        with self.assertRaises(InputError):
            load_chainspec(later_only)
        strict = copy.deepcopy(raw)
        strict["policy"]["missing_schedule_entry"] = "error"
        with self.assertRaises(InputError):
            load_chainspec(strict)

    def test_reserve_branch_at_target(self) -> None:
        spec = load_chainspec(spec_data())
        parent = Header(header(blob_used=14 * 131072, excess=0))
        self.assertEqual(expected_excess(spec, parent, True, "bpo2"), (611669, "reserve", 0))

    def test_full_block_branches_agree(self) -> None:
        spec = load_chainspec(spec_data())
        parent = Header(header(blob_used=21 * 131072, excess=0))
        self.assertEqual(expected_excess(spec, parent, True, "bpo2"), (917504, "reserve", 917504))

    def test_reserve_threshold(self) -> None:
        spec = load_chainspec(spec_data())
        below = Header(header(excess=209747756))
        above = Header(header(excess=209747757))
        self.assertEqual(expected_excess(spec, below, True, "bpo2")[1], "reserve")
        self.assertEqual(expected_excess(spec, above, True, "bpo2")[1], "normal")
        off = load_chainspec(spec_data(reserve=None))
        self.assertEqual(expected_excess(off, below, True, "bpo2")[1], "normal")

    def test_fork_boundary_uses_new_fraction(self) -> None:
        parent = header(timestamp=TIMES["bpo1"] - 12, excess=60000000, blob_used=6 * 131072)
        child = header(timestamp=TIMES["bpo1"], excess=60000000, blob_used=10 * 131072, fee=159773)
        data = pair(parent, child)
        errors = texts(data, "blob-base-fee", "error")
        self.assertEqual(errors, ["stated blob base fee 159773, expected 1324 (excess 60000000, fraction 8346193)"])
        self.assertEqual(len(texts(data, "blob-base-fee", "warn")), 1)
        self.assertTrue(texts(data, "blob-base-fee", "warn")[0].startswith("previous-fork fraction"))
        info = texts(data, "fork-schedule", "info")
        self.assertEqual(info, ["fork boundary osaka to bpo1: target 6 to 10, max 9 to 15, fraction 5007716 to 8346193"])

    def test_previous_fork_diagnostic_skips_over_limit_exponent(self) -> None:
        spec_obj = spec_data()
        spec_obj["blobSchedule"]["cancun"]["baseFeeUpdateFraction"] = 1
        spec_obj["blobSchedule"]["prague"]["baseFeeUpdateFraction"] = 100
        spec = load_chainspec(spec_obj)
        headers = load_headers([header(number=1, timestamp=TIMES["prague"], excess=3000, fee=2)])
        found = header_findings(spec, headers)
        errors = [f.message for f in found if f.check == "blob-base-fee" and f.severity == "error"]
        warns = [f.message for f in found if f.check == "blob-base-fee" and f.severity == "warn"]
        self.assertEqual(errors, ["stated blob base fee 2, expected 10686474567837 (excess 3000, fraction 100)"])
        self.assertEqual(warns, [])

    def test_osaka_inherits_prague_schedule(self) -> None:
        spec = load_chainspec(spec_data())
        osaka = schedule_for(spec, "osaka")
        self.assertEqual((osaka.target, osaka.max, osaka.fraction), (6, 9, 5007716))
        data = pair(header(timestamp=TIMES["prague"] + 12, excess=1000), header(timestamp=TIMES["osaka"], excess=1000))
        self.assertEqual(texts(data, "fork-schedule", "info"), ["fork boundary prague to osaka: target 6 to 6, max 9 to 9, fraction 5007716 to 5007716"])
        extra = spec_data()
        extra["forks"].pop("bpo2")
        warns = [f.message for f in chainspec_findings(load_chainspec(extra))]
        self.assertEqual(warns, ["blobSchedule has an entry for bpo2 but forks has no activation time for it"])

    def test_missing_entry_error_policy(self) -> None:
        with self.assertRaises(InputError):
            load_chainspec(spec_data(policy="error"))
        full = spec_data(policy="error")
        full["blobSchedule"]["osaka"] = dict(SCHEDULE["prague"])
        self.assertEqual(schedule_for(load_chainspec(full), "osaka").fraction, 5007716)
        first = spec_data()
        del first["blobSchedule"]["cancun"]
        with self.assertRaises(InputError):
            load_chainspec(first)
        unknown = spec_data()
        unknown["forks"]["shanghai"] = 1
        with self.assertRaises(InputError):
            load_chainspec(unknown)

    def test_blob_gas_not_multiple_or_over_max(self) -> None:
        data = pair(header(), header(blob_used=131073))
        self.assertEqual(len(texts(data, "excess-blob-gas", "error")), 1)
        over = pair(header(), header(blob_used=22 * 131072))
        self.assertEqual(len(texts(over, "excess-blob-gas", "error")), 1)
        ok = pair(header(), header(blob_used=21 * 131072))
        self.assertEqual(texts(ok, "excess-blob-gas", "error"), [])

    def test_mainnet_shaped_sequence_clean(self) -> None:
        spec = load_chainspec(read_json(os.path.join(SAMPLES, "chainspec.json")))
        headers = load_headers(read_json(os.path.join(SAMPLES, "clean_sequence.json")))
        found = header_findings(spec, headers)
        self.assertEqual([f for f in found if f.severity != "info"], [])
        boundaries = [f.message.split(":")[0] for f in found if f.check == "fork-schedule"]
        self.assertEqual(boundaries, ["fork boundary cancun to prague", "fork boundary prague to osaka", "fork boundary osaka to bpo1", "fork boundary bpo1 to bpo2"])

    def test_float_field_exit_2(self) -> None:
        code, out, err = run_cli([os.path.join(SAMPLES, "chainspec.json"), os.path.join(SAMPLES, "bad_input.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: ") and err.endswith("a float literal is not allowed; every field is an integer" + chr(10)))
        for bad in (dict(header(), gas_limit="60000000"), dict(header(), number=True), dict(header(), extra=1)):
            with self.assertRaises(InputError):
                load_headers([bad])
        with self.assertRaises(InputError):
            load_headers([header(number=1), header(number=3)])
        with self.assertRaises(InputError):
            load_headers([header(number=1, timestamp=BPO2_TIME), header(number=2, timestamp=BPO2_TIME - 1)])

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run_cli([os.path.join(SAMPLES, "chainspec.json"), os.path.join(SAMPLES, "clean_sequence.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 2, errors: 0, warnings: 0" + chr(10)))

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run_cli([os.path.join(SAMPLES, "chainspec.json"), os.path.join(SAMPLES, "bad_sequence.json")])
        self.assertEqual((code, err), (1, ""))
        for check in ("base-fee error", "excess-blob-gas error", "blob-base-fee error", "blob-base-fee warn"):
            self.assertIn(" " + check + ": ", out)
        self.assertEqual(run_cli(["only-one-file"])[0], 2)


if __name__ == "__main__":
    unittest.main()
