---
name: csv-analyzer
description: Summarise CSV files - row counts, column types, missing values and quick stats. Use when the user shares a CSV or asks what is in a spreadsheet export.
metadata:
  version: 0.2.0
  tags: csv, data, spreadsheets
---

# CSV analyzer

Run `scripts/summarize.py` on the file first; it needs only the Python standard library.

```bash
python scripts/summarize.py data.csv
```

Then answer the user's question using the summary. Mention columns with many missing values.
