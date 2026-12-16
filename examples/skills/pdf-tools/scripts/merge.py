#!/usr/bin/env python3
"""Merge PDFs: merge.py OUT.pdf IN1.pdf IN2.pdf ... (needs: pip install pypdf)."""

import sys


def main(argv):
    if len(argv) < 3:
        print("usage: merge.py OUT.pdf IN1.pdf IN2.pdf [...]", file=sys.stderr)
        return 2
    from pypdf import PdfWriter

    writer = PdfWriter()
    for path in argv[1:]:
        writer.append(path)
    with open(argv[0], "wb") as handle:
        writer.write(handle)
    print("wrote", argv[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
