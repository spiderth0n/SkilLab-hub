#!/usr/bin/env python3
"""Summarise a CSV file with the standard library only."""

import csv
import sys


def main(argv):
    if not argv:
        print("usage: summarize.py FILE.csv", file=sys.stderr)
        return 2
    with open(argv[0], newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    print("rows:", len(rows))
    if not rows:
        return 0
    for column in rows[0]:
        values = [r[column] for r in rows if r[column] not in ("", None)]
        numbers = []
        for v in values:
            try:
                numbers.append(float(v))
            except ValueError:
                pass
        line = "%s: %d missing" % (column, len(rows) - len(values))
        if numbers and len(numbers) == len(values):
            line += ", min %g, max %g, mean %g" % (min(numbers), max(numbers), sum(numbers) / len(numbers))
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
