---
name: pdf-tools
description: Extract text from PDF files. Use when the user asks to read or pull text out of a PDF.
license: MIT
metadata:
  version: 1.0.0
  tags: pdf, documents
---

# PDF tools

## Extract text

Run `scripts/extract_text.py` with the PDF path. It prints the text of every page.

```bash
python scripts/extract_text.py report.pdf
```

If the PDF is scanned (no text layer), say so and suggest OCR instead of guessing.
