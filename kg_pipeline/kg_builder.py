"""Builds a knowledge graph from LangExtract's `AnnotatedDocument` results.

Per docs/langextract-spec-v1.0.md §3.6/§0, LangExtract's output is a *flat*
list of `extraction_class` + `extraction_text` + `attributes` -- there is no
native (head, relation, tail) triple structure, and `group_index` is not a
reliable substitute (it degenerates to a plain sequence number whenever the
model emits one extraction per group, which is the common case).

This module resolves that gap using the schema convention established in
run_pipeline.py's few-shot examples:
  - `extraction_class="entity"`   -> becomes a graph node.
  - `extraction_class="relationship"` -> becomes a graph edge, with
    `attributes["head"]`/`attributes["tail"]` naming the two entities it
    connects (by their original extraction text).

Ungrounded extractions (`char_interval is None`) are *not* silently
dropped -- they still become nodes/edges, but are flagged `grounded=False`
in their provenance entry, per docs/langextract-spec-v1.0.md §3.6's
guidance to identify (not necessarily discard) ungrounded results.
"""

from __future__ import annotations

import dataclasses

from langextract.core import data as lx_data

import kg_model
import mineru_adapter

HEAD_TAIL_KEYS = ("head", "tail")


@dataclasses.dataclass
class BuildSummary:
  """Counters reported after a build pass, for the run summary printout."""

  total_extractions: int = 0
  entity_count: int = 0
  relationship_count: int = 0
  grounded_count: int = 0
  unresolved_head_tail: int = 0
  skipped_unknown_class: int = 0


def _alignment_status_value(extraction: lx_data.Extraction) -> str | None:
  if extraction.alignment_status is None:
    return None
  return extraction.alignment_status.value


def _provenance_entry(
    extraction: lx_data.Extraction,
    document_id: str,
    offset_map: dict[str, list[mineru_adapter.OffsetEntry]],
) -> kg_model.ProvenanceEntry:
  char_interval = extraction.char_interval
  start = char_interval.start_pos if char_interval else None
  end = char_interval.end_pos if char_interval else None
  bbox, page_idx = mineru_adapter.resolve_bbox(offset_map, document_id, start, end)
  return kg_model.ProvenanceEntry(
      document_id=document_id,
      page_idx=page_idx,
      char_interval=(start, end) if char_interval else None,
      bbox=bbox,
      alignment_status=_alignment_status_value(extraction),
      grounded=char_interval is not None,
  )


def _node_from_entity(
    extraction: lx_data.Extraction,
    document_id: str,
    offset_map: dict[str, list[mineru_adapter.OffsetEntry]],
) -> kg_model.NodeRecord:
  node_id = kg_model.normalize_node_id(extraction.extraction_text)
  return kg_model.NodeRecord(
      node_id=node_id,
      label=extraction.extraction_text,
      node_type="entity",
      attributes=dict(extraction.attributes or {}),
      provisional=False,
      provenance=[_provenance_entry(extraction, document_id, offset_map)],
  )


def _provisional_node(label: str) -> kg_model.NodeRecord:
  return kg_model.NodeRecord(
      node_id=kg_model.normalize_node_id(label),
      label=label,
      node_type="entity",
      attributes={},
      provisional=True,
      provenance=[],
  )


def build_graph(
    annotated_documents: list[lx_data.AnnotatedDocument],
    offset_map: dict[str, list[mineru_adapter.OffsetEntry]],
    backend: kg_model.GraphBackend,
) -> BuildSummary:
  """Populates `backend` from `annotated_documents`, returning a summary.

  Two passes per document: entities first (so relationship edges in the
  second pass can resolve `head`/`tail` against already-known nodes),
  then relationships.
  """
  summary = BuildSummary()

  for adoc in annotated_documents:
    document_id = adoc.document_id
    extractions = adoc.extractions or []

    entity_extractions = [e for e in extractions if e.extraction_class == "entity"]
    relationship_extractions = [
        e for e in extractions if e.extraction_class == "relationship"
    ]
    other_extractions = [
        e
        for e in extractions
        if e.extraction_class not in ("entity", "relationship")
    ]
    summary.skipped_unknown_class += len(other_extractions)
    for e in other_extractions:
      print(
          f"  [warn] {document_id}: unknown extraction_class="
          f"{e.extraction_class!r} (expected 'entity' or 'relationship'); "
          "skipped."
      )

    # Pass 1: entities -> nodes.
    for extraction in entity_extractions:
      summary.total_extractions += 1
      summary.entity_count += 1
      if extraction.char_interval is not None:
        summary.grounded_count += 1
      backend.add_node(_node_from_entity(extraction, document_id, offset_map))

    # Pass 2: relationships -> edges, resolving head/tail against nodes
    # added in pass 1 (or creating provisional nodes if unresolved).
    for extraction in relationship_extractions:
      summary.total_extractions += 1
      summary.relationship_count += 1
      if extraction.char_interval is not None:
        summary.grounded_count += 1

      attrs = dict(extraction.attributes or {})
      head_text = attrs.pop("head", None)
      tail_text = attrs.pop("tail", None)
      relation = attrs.pop("type", extraction.extraction_class)
      # Keep the matched span as context for human review.
      attrs["context"] = extraction.extraction_text

      if not head_text or not tail_text:
        summary.unresolved_head_tail += 1
        print(
            f"  [warn] {document_id}: relationship {extraction.extraction_text!r} "
            "missing head/tail attribute; edge skipped."
        )
        continue

      head_id = kg_model.normalize_node_id(head_text)
      tail_id = kg_model.normalize_node_id(tail_text)

      if backend.get_node(head_id) is None:
        summary.unresolved_head_tail += 1
        print(f"  [warn] {document_id}: head {head_text!r} not found among "
              "extracted entities; creating provisional node.")
        backend.add_node(_provisional_node(head_text))
      if backend.get_node(tail_id) is None:
        summary.unresolved_head_tail += 1
        print(f"  [warn] {document_id}: tail {tail_text!r} not found among "
              "extracted entities; creating provisional node.")
        backend.add_node(_provisional_node(tail_text))

      backend.add_edge(
          kg_model.EdgeRecord(
              src_id=head_id,
              dst_id=tail_id,
              relation=str(relation),
              attributes=attrs,
              provenance=[_provenance_entry(extraction, document_id, offset_map)],
          )
      )

  return summary
