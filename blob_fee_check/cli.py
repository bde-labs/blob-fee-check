import sys
from typing import List

from .checks import chainspec_findings, header_findings
from .model import InputError, load_chainspec, load_headers, read_json

USAGE = "error: expected CHAINSPEC HEADERS..."


def main(argv: List[str]) -> int:
    if len(argv) < 2 or any(a == "" or a.startswith("--") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    lines: List[str] = []
    errors = 0
    warns = 0
    path = argv[0]
    try:
        spec = load_chainspec(read_json(path))
        found = [(path, f) for f in chainspec_findings(spec)]
        for name in argv[1:]:
            path = name
            found += [(name, f) for f in header_findings(spec, load_headers(read_json(name)))]
    except InputError as exc:
        print("error: %s: %s" % (path, exc), file=sys.stderr)
        return 2
    for name, f in found:
        lines.append(f.line(name))
        errors += f.severity == "error"
        warns += f.severity == "warn"
    for line in lines:
        print(line)
    print("files: %d, errors: %d, warnings: %d" % (len(argv), errors, warns))
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
