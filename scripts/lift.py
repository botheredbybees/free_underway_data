"""Development tool, not part of the shipped package.

Moves legacy code and tests into this repo without anyone retyping them.

    python scripts/lift.py copy  --src FILE --lines 207-262[,314-320] --dest FILE [--append]
    python scripts/lift.py tests --src TESTFILE --names a,b,c --dest FILE --map map.json [--append]

`copy` writes the chosen line ranges (1-based, inclusive, in the order given)
byte for byte, apart from the ticket references removed by `scrub_line`.
`tests` copies the named top-level definitions, rewrites `sat.<name>` to
`<name>`, prints the import lines the result needs and reports any leftover
`sat` token on stderr (exit 1; the file is still written so it can be fixed).
Both refuse to overwrite an existing destination unless `--append` is given.
"""
import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

PACKAGE = "free_underway_data"


def scrub_line(line):
    """Remove ' (<ticket>)' / ' (<ticket>, <ticket>)' and a leading '<ticket>: '."""
    line = re.sub(r"\s*\((?:NDO-\d+(?:,\s*)?)+\)", "", line)
    return re.sub(r"\bNDO-\d+:\s*", "", line)


def read_lines(path):
    """Split on \\n only, keeping each line ending (and a missing final newline) exactly."""
    text = Path(path).read_bytes().decode("utf-8")
    parts = text.split("\n")
    lines = [p + "\n" for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def write_out(dest, text, append):
    dest = Path(dest)
    if dest.exists() and not append:
        sys.exit(f"error: {dest} exists; give --append to add to it")
    mode = "ab" if append else "wb"
    with open(dest, mode) as fh:
        fh.write(text.encode("utf-8"))


def parse_ranges(spec, total):
    ranges = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d+)-(\d+)\s*", part)
        if not m:
            sys.exit(f"error: bad range {part!r}; expected START-END")
        start, end = int(m.group(1)), int(m.group(2))
        if not 1 <= start <= end <= total:
            sys.exit(f"error: range {start}-{end} is outside the source (1-{total})")
        ranges.append((start, end))
    return ranges


def cmd_copy(args):
    lines = read_lines(args.src)
    out = []
    for start, end in parse_ranges(args.lines, len(lines)):
        out.extend(scrub_line(line) for line in lines[start - 1:end])
    write_out(args.dest, "".join(out), args.append)
    return 0


def top_level_names(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def cmd_tests(args):
    src_text = Path(args.src).read_bytes().decode("utf-8")
    src_lines = read_lines(args.src)
    wanted = [n.strip() for n in args.names.split(",") if n.strip()]
    mapping = json.loads(Path(args.map).read_text())

    chunks, defined = [], set()
    for node in ast.parse(src_text).body:
        names = top_level_names(node)
        if not set(names) & set(wanted):
            continue
        defined.update(names)
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        chunks.append("".join(src_lines[start - 1:node.end_lineno]))
    missing = [n for n in wanted if n not in defined]
    if missing:
        sys.exit(f"error: not found as a top-level function, class or assignment: {', '.join(missing)}")

    text = "\n\n".join(re.sub(r"(?<![\w.])sat\.(\w+)", r"\1", c).rstrip("\n") + "\n" for c in chunks)

    used = set()
    for chunk in chunks:
        for n in ast.walk(ast.parse(re.sub(r"(?<![\w.])sat\.(\w+)", r"\1", chunk))):
            if isinstance(n, ast.Name):
                used.add(n.id)
    by_module = defaultdict(list)
    for name in sorted(used - defined):
        if name in mapping:
            by_module[mapping[name]].append(name)

    dest = Path(args.dest)
    offset = 0
    if args.append and dest.exists():
        prior = dest.read_bytes().decode("utf-8")
        if prior and not prior.endswith("\n"):
            text = "\n" + text
            offset = prior.count("\n") + 1
        else:
            offset = prior.count("\n")
    write_out(dest, text, args.append)

    for module in sorted(by_module):
        print(f"from {PACKAGE}.{module} import {', '.join(by_module[module])}")

    leftovers = [(n, line) for n, line in enumerate(text.split("\n"), offset + 1)
                 if re.search(r"\bsat\b", line)]
    for n, line in leftovers:
        print(f"line {n}: {line}", file=sys.stderr)
    if leftovers:
        print(f"error: {len(leftovers)} leftover 'sat' token line(s) in {dest}; fix by hand", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("copy", help="copy line ranges byte for byte, removing ticket references")
    c.add_argument("--src", required=True)
    c.add_argument("--lines", required=True, help="e.g. 207-262,314-320")
    c.add_argument("--dest", required=True)
    c.add_argument("--append", action="store_true")
    c.set_defaults(func=cmd_copy)

    t = sub.add_parser("tests", help="port named top-level test functions, rewriting sat.<name>")
    t.add_argument("--src", required=True)
    t.add_argument("--names", required=True, help="comma-separated top-level names")
    t.add_argument("--dest", required=True)
    t.add_argument("--map", required=True, help="JSON {name: module}")
    t.add_argument("--append", action="store_true")
    t.set_defaults(func=cmd_tests)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
