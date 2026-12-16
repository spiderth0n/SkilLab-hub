#!/usr/bin/env python3
"""Print the text of every page of a PDF (needs: pip install pypdf)."""

import sys


def main(argv):
    if not argv:
        print("usage: extract_text.py FILE.pdf", file=sys.stderr)
        return 2
    from pypdf import PdfReader

    reader = PdfReader(argv[0])
    for number, page in enumerate(reader.pages, 1):
        print("--- page %d ---" % number)
        print(page.extract_text() or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
