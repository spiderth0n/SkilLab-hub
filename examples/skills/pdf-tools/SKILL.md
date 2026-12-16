---
name: pdf-tools
description: Extract text from PDFs, merge several PDFs into one, and fill PDF forms. Use when the user asks to read, combine or fill in a PDF file.
license: MIT
metadata:
  version: 1.1.0
  tags: pdf, documents, forms
---

# PDF tools

## Extract text

Run `scripts/extract_text.py` with the PDF path. It prints the text of every page.

```bash
python scripts/extract_text.py report.pdf
```

If the PDF is scanned (no text layer), say so and suggest OCR instead of guessing.

## Merge PDFs

Run `scripts/merge.py` with the output path first, then the inputs in order.

```bash
python scripts/merge.py combined.pdf a.pdf b.pdf
```

## Fill forms

Read [references/forms.md](references/forms.md) before filling a form; field names differ from the labels on the page.
