"""Generates a richer, entity/relationship-dense sample PDF.

Reuses `create_sample_pdf.create_sample_pdf()`'s dependency-free PDF
builder with custom page content, specifically to validate the
kg_pipeline/ BridgePipeline's relationship-edge resolution (the original
`sample.pdf` used for the MinerU MVP test has no real relationships in it,
so it only ever produced graph nodes, never edges).

English-only content by design: the hand-rolled `/Helvetica` base font has
no CJK glyphs (see create_sample_pdf.py docstring), so Chinese text would
render as blank/garbage in the PDF and defeat the purpose of a realistic
MinerU OCR/text-layer extraction test.
"""

from __future__ import annotations

import pathlib

from create_sample_pdf import create_sample_pdf

RICH_PAGE_LINES = [
    # (font_size, x, y, text)
    (20, 72, 730, "AI Industry Partnership Announcement"),
    (12, 72, 700, "San Francisco -- A major partnership was announced today."),
    (14, 72, 665, "Section 1. The Agreement"),
    (12, 72, 645,
     "OpenAI and Anthropic signed a 200 million USD AI safety partnership"),
    (12, 72, 630, "agreement in San Francisco."),
    (14, 72, 595, "Section 2. Leadership"),
    (12, 72, 575,
     "OpenAI CEO Sam Altman and Anthropic CEO Dario Amodei attended the"),
    (12, 72, 560, "signing ceremony."),
    (14, 72, 525, "Section 3. Next Steps"),
    (12, 72, 505,
     "Sam Altman announced plans to jointly establish a research lab with"),
    (12, 72, 490, "Anthropic."),
    (12, 72, 460, "Microsoft, an existing OpenAI investor, was not present at the event."),
]


if __name__ == "__main__":
  output_path = pathlib.Path(__file__).parent / "sample_rich.pdf"
  result = create_sample_pdf(output_path, lines=RICH_PAGE_LINES)
  print(f"Rich sample PDF written to: {result.resolve()} ({result.stat().st_size} bytes)")
