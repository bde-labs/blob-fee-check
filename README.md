# blob-fee-check

Offline recheck of synthetic Ethereum blob-fee headers against a declared chainspec.

[![Checks](https://github.com/bde-labs/blob-fee-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/blob-fee-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own file
uvx --from git+https://github.com/bde-labs/blob-fee-check blob-fee-check path/to/chainspec.json path/to/headers.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/blob-fee-check
blob-fee-check path/to/chainspec.json path/to/headers.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/blob-fee-check.git && cd blob-fee-check
python3 -B -m blob_fee_check samples/chainspec.json samples/clean_sequence.json
```

The bundled sample exits 0:

```
files: 2, errors: 0, warnings: 0
```

The command is `python3 -B -m blob_fee_check CHAINSPEC HEADERS...`. `--bogus`, fewer than two files, or a bad file exits 2. Exit 1 when any finding is an error. Exit 0 otherwise. Info lines may precede the totals line.

An offline recheck of made-up Ethereum block header sequences. It reads a declared chainspec (fork timestamps and the `blobSchedule`) and a list of synthetic headers, recomputes every fee field with exact Python integers, and flags any header whose stated value is wrong. It is a teaching and regression aid on made-up data, not a node, a fee forecast or advice. No RPC calls, no network, no keys, no floats.

## Run

    python3 -B -m blob_fee_check CHAINSPEC HEADERS...
    bash check

Output is one line per finding, `FILE: #NUMBER CHECK-ID SEVERITY: message`, then `files: F, errors: X, warnings: W`. Exit 0 when no finding is an error, 1 when any is, 2 for bad input or usage: invalid JSON, a float or string where an integer is expected, an unknown key or fork name, a timestamp that goes backwards, a number that is not the previous number plus 1, a missing schedule entry when the policy is `error`, or numbers too large to recompute. An argument starting with `--`, an empty argument or fewer than two files also exits 2.

Fork order is fixed: cancun, prague, osaka, bpo1, bpo2, bpo3, bpo4, bpo5. Only what the chainspec declares is used; no BPO3 or later value is built in. The active fork of a header is the last one whose time is at or before its timestamp; headers before the first fork have no blob checks except that their blob fields count as 0 for a child.

## Checks

1. `fork-schedule` (EIP-7840, EIP-7892): a fork without its own `blobSchedule` entry inherits the nearest earlier entry (policy `inherit`) or the chainspec is rejected (policy `error`). One `info` per fork boundary shows the old and new target, max and update fraction. A `warn` is given for a schedule entry whose fork has no activation time.
2. `base-fee` (EIP-1559): target is the parent gas limit divided by 2. Equal to target: unchanged. Above: parent plus the larger of parent x delta / target / 8 and 1. Below: parent minus parent x delta / target / 8. The gas limit must be strictly within parent plus or minus parent / 1024 and at least 5000, and gas used may not exceed the gas limit.
3. `excess-blob-gas` (EIP-4844, EIP-7691, EIP-7918): blob gas used must be a multiple of 131072 and at most max x 131072 for the header's own fork. The expected excess uses the child's schedule: 0 when parent excess plus parent used is below the target gas (branch `zero`); at or after `reserve_price_from`, when 8192 x parent base fee is above 131072 x fake_exponential(1, parent excess, fraction), parent excess plus parent used x (max - target) / max (branch `reserve`); otherwise parent excess plus parent used minus the target gas (branch `normal`). A parent before Cancun counts as 0.
4. `blob-base-fee` (EIP-4844): fake_exponential(1, excess, own fraction) with the EIP's integer loop. A different stated fee is an error, with a warning `previous-fork fraction` when it equals the result with the previous fork's fraction. A wrong stated excess that equals the formula without the reserve price gets a warning `pre-7918`.

## Policy input

`missing_schedule_entry` is `inherit` or `error`. The blob fee exponent (excess over fraction) is limited to 2000 so the loop always ends.

## Limits

Not modelled: transaction validity, the per-transaction gas cap, the consensus-layer sidecar and PeerDAS, priority fees and burns, fetching headers from a node, BPO3 and later or Glamsterdam parameters. Prior art (kenny-ish/blob-basefee-rs, MIT; the execution-specs) is cited, not copied.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/blob-fee-check/issues) or start a [discussion](https://github.com/bde-labs/blob-fee-check/discussions). Run `bash check` from the repository root to verify all tests offline.
