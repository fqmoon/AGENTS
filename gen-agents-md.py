#!/usr/bin/env python3
"""Merge numbered AGENTS instruction fragments into a single AGENTS.md.

Input files are discovered next to this script.  A file participates in the
merge only when its name follows the convention

    NNN-name.md

where NNN is exactly three decimal digits and name is a non-empty identifier
made of letters, digits, underscores and hyphens.  Files that do not match are
ignored, and the scan never descends into subdirectories.

Digits define the merge order only: the fragments are concatenated by
ascending number, separated by a blank line.  Every number contributes exactly
one file, so a number appearing twice is an error.  Alternative fragments for
the same slot live in the variants/ subdirectory, which is never scanned.
Switching a variant is a plain file move:

    mv 050-wsl2.md variants/ && mv variants/050-windows.md .

Because the scan skips subdirectories, a forgotten move silently drops that
section; the "included fragments" line in the output header is what makes it
visible.

The merged file starts with a short note recording the command that produced
it: the interpreter as invoked, every argument as an absolute path, so the
line can be pasted into a shell from any directory.  The note also lists the
fragments that were merged, which is the only lasting evidence of which
variant of each slot was active.

Usage:

    python3 gen-agents-md.py OUTPUT_DIR

Example:

    python3 gen-agents-md.py ~/.pi/agent

Exit status is 0 after the merge is written, and 1 when the input files cannot
be scanned, two fragments share a number, or reading/writing fails.  All
validation happens before the output file is touched, and the output is
replaced atomically, so a failing run never leaves a truncated AGENTS.md.
"""

import argparse
import os
from pathlib import Path
import re
import shlex
import sys

FILE_NAME = "AGENTS.md"
VARIANT_DIR = "variants"
FILE_PATTERN = re.compile(r"([0-9]{3})-([A-Za-z0-9][A-Za-z0-9_-]*)\.md")


def discover(root):
    """Return ({number: path}, [error, ...]) for the fragments next to `root`.

    Files under the same number are alternatives that must not be active at
    the same time; they are reported instead of guessed between.
    """
    groups = {}
    for entry in root.iterdir():
        if not entry.is_file():
            continue
        match = FILE_PATTERN.fullmatch(entry.name)
        if match is None:
            continue
        groups.setdefault(match.group(1), []).append(entry)

    chosen = {}
    errors = []
    for number in sorted(groups, key=int):
        members = sorted(groups[number], key=lambda path: path.name)
        if len(members) > 1:
            names = ", ".join(path.name for path in members)
            errors.append(
                f"number {number} has {len(members)} files ({names}); "
                f"keep one and move the others into {VARIANT_DIR}/"
            )
        else:
            chosen[number] = members[0]
    return chosen, errors


def build_header(paths, output, argv=None):
    """Describe what produced the merge, as the leading block of the output.

    The interpreter is recorded as invoked, every argument as an absolute path,
    so the line can be pasted into a shell from any directory.
    """
    if argv is None:
        argv = getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv]
    command = shlex.join(
        [argv[0]]
        + [
            token if token.startswith("-") else str(Path(token).expanduser().resolve())
            for token in argv[1:]
        ]
    )
    sources = ", ".join(path.name for path in paths)
    return "\n".join([
        f"> 本文件由 {Path(__file__).name} 生成，请勿手改。",
        f"> 重新生成：`{command}`",
        f"> 纳入片段：`{sources}`",
    ])


def render(paths, header):
    """Read every source in order and join them with a blank line between."""
    parts = [header]
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            parts.append(handle.read())
    return "\n\n".join(part.strip() for part in parts) + "\n"


def create_temporary(parent):
    """Open a fresh temporary file in `parent` and return (path, handle)."""
    for attempt in range(1, 101):
        candidate = parent / f".{FILE_NAME}-{os.getpid()}-{attempt}.tmp"
        try:
            return candidate, open(candidate, "x", encoding="utf-8")
        except FileExistsError:
            continue
    raise OSError(f"cannot create a temporary file in {parent}")


def write_atomic(path, text):
    """Write `text` to `path` via a temporary file and an atomic rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = None

    temporary, handle = create_temporary(path.parent)
    try:
        with handle:
            handle.write(text)
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def fail(errors):
    for message in errors:
        print(f"error: {message}", file=sys.stderr)
    return 1


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("output_dir", help="output directory (required)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    root = Path(__file__).resolve().parent

    try:
        chosen, errors = discover(root)
    except OSError as exc:
        return fail([f"cannot scan {root}: {exc}"])

    if errors:
        return fail(errors)
    if not chosen:
        return fail([f"no input files in {root}: expected files named NNN-name.md"])

    paths = list(chosen.values())
    output = (Path(args.output_dir).expanduser() / FILE_NAME).resolve()
    try:
        merged = render(paths, build_header(paths, output))
    except (OSError, UnicodeError) as exc:
        return fail([f"cannot read input file: {exc}"])

    try:
        write_atomic(output, merged)
    except OSError as exc:
        return fail([f"cannot write {output}: {exc}"])

    print(f"Merging {FILE_NAME}:")
    for index, path in enumerate(paths, start=1):
        print(f"  {index}. {path.name}")
    print()
    print(f"Written to: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
