# Bundled assets

## handwriting.ttf

Subset of **Schoolbell** Regular v1.001 by Font Diner, Inc., licensed under the
**Apache License 2.0** (permissive; commercial use allowed).

- Source: <https://github.com/google/fonts/tree/main/apache/schoolbell>
- Subset to the glyphs the CRF generator writes by hand
  (`A-Z a-z 0-9` and `space - , . / ( ) %`):

```bash
fonttools subset Schoolbell-Regular.ttf \
  --text="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 -,./()%" \
  --output-file=handwriting.ttf --no-hinting --desubroutinize
```

The font is embedded into generated HTML as a base64 data URI so the documents
stay self-contained and render identically on any machine.

## iop-medications.txt

Plain list of viable IOP-lowering medication names (one per line, copied
from `exemplars/iop-medications.txt`). The CRF generator uses it as the pool
of names written on the medications list.
