"""Adapts MinerU's `*_content_list.json` output into LangExtract `Document`s.

Per docs/mineru-api-spec_v1.0.md §2.4/4.2, a MinerU `content_list.json` is a
flat, reading-order JSON array of elements, each with `type`/`page_idx`/
`bbox` plus type-specific fields (`text` for `type="text"`/`"equation"`,
`table_body` etc. for `type="table"`/`"image"`). Per
docs/langextract-spec-v1.0.md §1.2, LangExtract only accepts plain-text
`Document(text=..., document_id=...)` input -- so this module bridges the
two contracts, and additionally preserves enough provenance to map a
LangExtract `char_interval` back to a MinerU `bbox`/`page_idx`.

v1 scope (see approved plan / kg_pipeline/CLAUDE.md): only `type="text"`
elements are consumed. `table`/`image`/`equation` handling is an explicit,
known TODO for a later iteration -- not silently mishandled, just skipped.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib

import langextract as lx


@dataclasses.dataclass
class OffsetEntry:
  """Maps a character span within a page's joined text back to its source
  MinerU element, so a LangExtract `char_interval` can be resolved to a
  `bbox` for provenance.
  """

  start: int
  end: int
  page_idx: int
  bbox: list[float] | None
  element_type: str


def load_content_list(path: str | pathlib.Path) -> list[dict]:
  """Loads and validates a MinerU `*_content_list.json` file.

  Raises:
    FileNotFoundError: if `path` does not exist.
    ValueError: if the file does not contain a JSON array.
  """
  path = pathlib.Path(path)
  if not path.exists():
    raise FileNotFoundError(f"MinerU content_list.json not found: {path}")
  data = json.loads(path.read_text(encoding="utf-8"))
  if not isinstance(data, list):
    raise ValueError(
        f"Expected a JSON array in {path}, got {type(data).__name__}"
    )
  return data


def build_documents(
    elements: list[dict],
) -> tuple[list[lx.data.Document], dict[str, list[OffsetEntry]]]:
  """Groups MinerU `text` elements by `page_idx` into LangExtract Documents.

  Args:
    elements: The parsed `content_list.json` array (see `load_content_list`).

  Returns:
    A tuple of:
      - One `lx.data.Document` per page that has at least one `text`
        element, with `document_id=f"page_{page_idx:04d}"`. Elements within
        a page are joined with "\\n", preserving MinerU's reading order.
      - A provenance map from `document_id` to the list of `OffsetEntry`
        describing where each original element landed in the joined text.
  """
  pages: dict[int, list[dict]] = {}
  for element in elements:
    if element.get("type") != "text":
      continue  # v1 scope: table/image/equation not consumed yet.
    text = element.get("text")
    if not text:
      continue
    page_idx = element.get("page_idx", 0)
    pages.setdefault(page_idx, []).append(element)

  documents: list[lx.data.Document] = []
  offset_map: dict[str, list[OffsetEntry]] = {}

  for page_idx in sorted(pages):
    document_id = f"page_{page_idx:04d}"
    parts: list[str] = []
    offsets: list[OffsetEntry] = []
    cursor = 0

    for element in pages[page_idx]:
      text = element["text"]
      start = cursor
      end = start + len(text)
      offsets.append(
          OffsetEntry(
              start=start,
              end=end,
              page_idx=page_idx,
              bbox=element.get("bbox"),
              element_type=element.get("type", "text"),
          )
      )
      parts.append(text)
      cursor = end + 1  # +1 accounts for the "\n" joiner inserted below.

    documents.append(
        lx.data.Document(text="\n".join(parts), document_id=document_id)
    )
    offset_map[document_id] = offsets

  return documents, offset_map


def resolve_bbox(
    offset_map: dict[str, list[OffsetEntry]],
    document_id: str,
    char_start: int | None,
    char_end: int | None,
) -> tuple[list[float] | None, int | None]:
  """Finds the MinerU element (bbox/page_idx) overlapping a char span.

  Used to attach provenance to a LangExtract `Extraction` once its
  `char_interval` (an offset into the page's joined text) is known.

  Returns:
    `(bbox, page_idx)` of the first offset entry whose span overlaps
    `[char_start, char_end)`, or `(None, None)` if there's no overlap (or
    the extraction wasn't grounded, i.e. `char_start`/`char_end` are None).
  """
  if char_start is None or char_end is None:
    return None, None
  for entry in offset_map.get(document_id, []):
    if entry.start <= char_start < entry.end or entry.start < char_end <= entry.end:
      return entry.bbox, entry.page_idx
  return None, None
