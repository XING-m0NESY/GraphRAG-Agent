"""Generate a minimal, dependency-free sample PDF for MinerU MVP testing.

This writes a valid single-page PDF by hand-assembling the PDF object
structure (no reportlab/fpdf required), so the MVP pipeline has zero
extra dependencies just to produce a test input file.

The page contains a title, a couple of paragraphs, and a small set of
numeric values arranged like a mini "table" (plain text, not a real PDF
table) -- specifically so the MinerU parsing result and the layout
fields (page_idx / bbox / text_level) documented in
docs/mineru-api-spec.md can be sanity-checked end to end.
"""

from __future__ import annotations

import pathlib

PAGE_LINES = [
    # (font_size, x, y, text)
    (20, 72, 720, "MinerU MVP Test Document"),
    (12, 72, 690, "Purpose: sample PDF used to validate the MinerU cloud API pipeline."),
    (14, 72, 655, "Section 1. Revenue Summary"),
    (12, 72, 630, "Total Revenue 2024: 1234567 USD"),
    (12, 72, 612, "Quarterly Breakdown: Q1=100 Q2=200 Q3=300 Q4=400"),
    (14, 72, 580, "Section 2. Notes"),
    (12, 72, 555, "This document is generated for MVP validation only."),
    (12, 72, 537, "It contains plain text and numeric values for extraction testing."),
]


def _escape_pdf_text(text: str) -> str:
  """Escapes characters that are special inside a PDF text-show string."""
  return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _build_content_stream(lines: list[tuple]) -> bytes:
  parts = []
  for font_size, x, y, text in lines:
    escaped = _escape_pdf_text(text)
    parts.append(f"BT /F1 {font_size} Tf {x} {y} Td ({escaped}) Tj ET")
  return "\n".join(parts).encode("latin-1")


def create_sample_pdf(
    path: str | pathlib.Path, lines: list[tuple] | None = None
) -> pathlib.Path:
  """Writes a minimal valid one-page PDF to `path` and returns the Path.

  Args:
    path: Destination file path.
    lines: Optional override for the page content, as a list of
      `(font_size, x, y, text)` tuples (same shape as `PAGE_LINES`).
      Defaults to `PAGE_LINES`. Text must be Latin-1/WinAnsi encodable --
      the hand-rolled `/Helvetica` base font used here has no CJK glyphs,
      so callers needing non-Latin test content should not pass it here.
  """
  path = pathlib.Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  lines = lines if lines is not None else PAGE_LINES

  content_stream = _build_content_stream(lines)
  stream_obj = (
      f"<< /Length {len(content_stream)} >>\nstream\n".encode("latin-1")
      + content_stream
      + b"\nendstream"
  )

  objects = [
      b"<< /Type /Catalog /Pages 2 0 R >>",
      b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
      (
          b"<< /Type /Page /Parent 2 0 R "
          b"/Resources << /Font << /F1 4 0 R >> >> "
          b"/MediaBox [0 0 612 792] /Contents 5 0 R >>"
      ),
      b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
      stream_obj,
  ]

  buf = bytearray()
  buf += b"%PDF-1.4\n"
  offsets = [0]  # object 0 is the reserved free-object entry.
  for index, obj in enumerate(objects, start=1):
    offsets.append(len(buf))
    buf += f"{index} 0 obj\n".encode("latin-1")
    buf += obj
    buf += b"\nendobj\n"

  xref_offset = len(buf)
  object_count = len(objects) + 1
  buf += f"xref\n0 {object_count}\n".encode("latin-1")
  buf += b"0000000000 65535 f \n"
  for offset in offsets[1:]:
    buf += f"{offset:010d} 00000 n \n".encode("latin-1")

  buf += b"trailer\n"
  buf += f"<< /Size {object_count} /Root 1 0 R >>\n".encode("latin-1")
  buf += b"startxref\n"
  buf += f"{xref_offset}\n".encode("latin-1")
  buf += b"%%EOF"

  path.write_bytes(bytes(buf))
  return path


if __name__ == "__main__":
  output_path = pathlib.Path(__file__).parent / "sample.pdf"
  result = create_sample_pdf(output_path)
  print(f"Sample PDF written to: {result.resolve()} ({result.stat().st_size} bytes)")
